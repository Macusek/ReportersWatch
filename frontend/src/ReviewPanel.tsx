import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import * as api from "./api";
import { boxAt, limit } from "./editorGeometry";
import MaskSurface, { type SurfaceMask } from "./MaskSurface";
import { EditorDialog, SaveSessionDialog } from "./EditorDialogs";
import {
  applyPlan,
  contains,
  freeInterval,
  grantReady,
  inside,
  ordinaryChanges,
  protectedPayload,
  resizeTimedMask,
  stepHistory,
  type EditorDraft,
  type EditorMask,
  type Grant,
  type History,
  type Interval,
} from "./editorSession";
import { materialName, statusLabels } from "./materials";
import { ReviewDiagnostics, ReviewTimeline } from "./ReviewTimeline";
import {
  activeEvents,
  isProtected,
  kinds,
  projectTimeline,
  seconds,
  type ReviewEvent,
  type Segment,
} from "./timelineProjection";
import "./editor.css";

type Props = {
  job: api.Job;
  onUnauthorized: () => void;
  session?: api.AuthSession;
  onJobUpdated?: (job: api.Job) => void;
};
type Mask = EditorMask;
type AccessRequest = Interval & {
  id: string;
  segmentId: string;
  remove?: boolean;
  selection?: Interval;
};
type OriginalClip = { grant: Grant; url: string };
type CachedClip = { url: string; size: number; timer: number };
const MAX_MASKS = 100;
const MAX_CACHED_CLIPS = 3;
const MAX_CACHED_BYTES = 96 * 1024 * 1024;
const wallClock = () => Date.now();
const spatial = (event: ReviewEvent) =>
  !!event.bbox && event.kind !== "VOICE" && event.kind !== "AUDIO_PII";
const protectedSegment = (segment?: Segment | null) =>
  !!segment && isProtected(segment.events[0]);
const localKey = (id: string) => `local:${id}`;
const clampTime = (time: number, start: number, end: number) =>
  limit(Math.round(time), start, end);

export default function ReviewPanel(props: Props) {
  const { job, onUnauthorized } = props;
  const [report, setReport] = useState<api.Review | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const request = new AbortController();
    api
      .getReview(job.id, request.signal)
      .then((value) => {
        if (value.preview_url !== `/jobs/${encodeURIComponent(job.id)}/preview`)
          throw new Error("Nieprawidłowy adres chronionego podglądu.");
        if (!request.signal.aborted) setReport(value);
      })
      .catch((failure) => {
        if (request.signal.aborted) return;
        if (failure instanceof api.ApiError && failure.status === 401)
          onUnauthorized();
        else
          setError(
            failure instanceof Error
              ? failure.message
              : "Podgląd jest niedostępny.",
          );
      });
    return () => request.abort();
  }, [job.id, job.version, onUnauthorized, attempt]);
  if (error)
    return (
      <section className="review-panel">
        <p className="form-error" role="alert">
          {error}
        </p>
        <button
          onClick={() => {
            setError("");
            setAttempt(attempt + 1);
          }}
        >
          Ponów pobranie podglądu
        </button>
      </section>
    );
  if (
    !report ||
    report.version !== job.version ||
    report.preview_url !== `/jobs/${encodeURIComponent(job.id)}/preview`
  )
    return <section role="status">Wczytywanie chronionego podglądu…</section>;
  return (
    <Editor key={`${job.id}:${report.version}`} {...props} report={report} />
  );
}

function Editor({
  job,
  session,
  onUnauthorized,
  onJobUpdated,
  report,
}: Props & { report: api.Review }) {
  const [initial] = useState<EditorDraft>({
    masks: report.corrections ?? [],
    protectedPlans: [],
  });
  const [history, setHistory] = useState<History>({
    past: [],
    present: initial,
    future: [],
  });
  const [selectedId, setSelectedId] = useState<string | null>(
    initial.masks.length === 1 ? localKey(initial.masks[0].id) : null,
  );
  const [ready, setReady] = useState(false);
  const [playerError, setPlayerError] = useState(false);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const [surfaceRevision, setSurfaceRevision] = useState(0);
  const [expanded, setExpanded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [ack, setAck] = useState(false);
  const [error, setError] = useState("");
  const [access, setAccess] = useState<AccessRequest | null>(null);
  const [accessBusy, setAccessBusy] = useState(false);
  const [accessError, setAccessError] = useState("");
  const [batchDialog, setBatchDialog] = useState(false);
  const [grants, setGrants] = useState<Grant[]>([]);
  const [clip, setClip] = useState<OriginalClip | null>(null);
  const [rangeMode, setRangeMode] = useState(false);
  const [range, setRange] = useState<Interval | null>(null);
  const [volume, setVolume] = useState(1);
  const video = useRef<HTMLVideoElement>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const monitor = useRef<HTMLDivElement>(null);
  const pendingTime = useRef<number | null>(null);
  const accessAbort = useRef<AbortController | null>(null);
  const cachedClips = useRef(new Map<string, CachedClip>());
  const duration = report.duration_ms;
  const bounds =
    report.width && report.height
      ? { width: report.width, height: report.height }
      : null;
  const { masks, protectedPlans } = history.present;
  const dirty = history.present !== initial;
  const clipStart = clip?.grant.start ?? 0;
  const projection = useMemo(
    () => projectTimeline(report.events),
    [report.events],
  );
  const allSegments = useMemo(() => {
    const replacements = new Set(masks.map((mask) => `correction-${mask.id}`));
    const locals: Segment[] = masks.map((mask, i) => ({
      id: localKey(mask.id),
      lane: mask.kind,
      label: mask.protectedId
        ? `Maska zastępcza ${i + 1}`
        : mask.operation === "remove"
          ? "Usunięcie maski"
          : `Lokalna maska ${i + 1}`,
      start: mask.start_ms,
      end: mask.end_ms,
      keyframes: mask.keyframes?.map((key) => key.at_ms),
      events: [
        {
          id: localKey(mask.id),
          kind: mask.kind,
          start_ms: mask.start_ms,
          end_ms: mask.end_ms,
          bbox: mask.bbox,
          is_placeholder: false,
          adapter: "editor-manual-mask-correction",
        },
      ],
    }));
    return [
      ...projection.segments.filter(
        (segment) => !replacements.has(segment.events[0].track_id ?? ""),
      ),
      ...locals,
    ].sort((a, b) => a.start - b.start);
  }, [masks, projection]);
  const eventToSegment = useMemo(() => {
    const links = new Map<string, Segment>();
    for (const segment of allSegments)
      for (const event of segment.events) links.set(event.id, segment);
    return links;
  }, [allSegments]);
  const selected = allSegments.find((item) => item.id === selectedId);
  const existing = masks.find((mask) => localKey(mask.id) === selectedId);
  const active = activeEvents(projection, time);
  const reviewable = job.status === "IN_REVIEW" && !playerError;

  useEffect(() => {
    const player = video.current;
    if (!ready || !player?.requestVideoFrameCallback) return;
    let callback = player.requestVideoFrameCallback(tick);
    function tick(_: number, { mediaTime }: VideoFrameCallbackMetadata) {
      if (player && !player.seeking)
        setTime(clipStart + Math.round(mediaTime * 1000));
      callback = player!.requestVideoFrameCallback(tick);
    }
    return () => player.cancelVideoFrameCallback(callback);
  }, [ready, clipStart]);
  useEffect(() => {
    const cache = cachedClips.current;
    return () => {
      accessAbort.current?.abort();
      for (const entry of cache.values()) {
        window.clearTimeout(entry.timer);
        URL.revokeObjectURL(entry.url);
      }
      cache.clear();
    };
  }, []);
  useEffect(() => {
    if (!clip) return;
    const timer = window.setTimeout(
      () => {
        video.current?.pause();
        pendingTime.current = clip.grant.start;
        setReady(false);
        setClip(null);
        setError(
          "Dostęp do klipu wygasł. Zmiany oczekują na ponowną weryfikację.",
        );
      },
      Math.max(0, clip.grant.deadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [clip]);

  function commit(value: EditorDraft) {
    setHistory((state) => ({
      past: [...state.past.slice(-79), state.present],
      present: value,
      future: [],
    }));
    setAck(false);
  }
  function step(redo: boolean) {
    setHistory((state) => stepHistory(state, redo));
    setAck(false);
  }
  function closeClip(position: number) {
    video.current?.pause();
    pendingTime.current = position;
    setReady(false);
    setDrawing(false);
    setClip(null);
    setTime(position);
  }
  function seek(ms: number) {
    const player = video.current ?? audio.current;
    const next = clampTime(ms, 0, duration);
    if (clip && !inside(next, clip.grant)) {
      closeClip(next);
      return;
    }
    if (ready && player) player.currentTime = (next - clipStart) / 1000;
    else pendingTime.current = next;
    setTime(next);
  }
  function togglePlayback() {
    const player = video.current ?? audio.current;
    if (!player) return;
    if (player.paused)
      void player.play().catch(() => setError("Odtwarzanie jest niedostępne."));
    else player.pause();
  }
  function activateClip(grant: Grant, url: string, scope: AccessRequest) {
    const start = scope.selection?.start ?? grant.start;
    const player = video.current;
    player?.pause();
    if (clip?.url === url && ready && player) {
      player.currentTime = (start - grant.start) / 1000;
    } else {
      pendingTime.current = start;
      setReady(false);
    }
    setPlayerError(false);
    setDrawing(false);
    setTime(start);
    setClip({ grant, url });
    setSelectedId(scope.segmentId);
    setRange(scope.selection ?? null);
    setAccess(null);
    setBatchDialog(false);
    if (scope.remove) stageRemoval(grant, scope.selection ?? grant);
  }

  function storeClip(receipt: string, blob: Blob, deadline: number) {
    const cache = cachedClips.current;
    function discard(key: string) {
      const entry = cache.get(key);
      if (!entry) return;
      window.clearTimeout(entry.timer);
      URL.revokeObjectURL(entry.url);
      cache.delete(key);
    }
    let bytes =
      blob.size +
      [...cache.values()].reduce((total, item) => total + item.size, 0);
    for (const [key, item] of cache) {
      if (cache.size < MAX_CACHED_CLIPS && bytes <= MAX_CACHED_BYTES) break;
      bytes -= item.size;
      discard(key);
    }
    const url = URL.createObjectURL(blob);
    cache.set(receipt, {
      url,
      size: blob.size,
      timer: window.setTimeout(
        () => discard(receipt),
        Math.max(0, deadline - wallClock()),
      ),
    });
    return url;
  }
  async function loadAccess(scope: AccessRequest, totp?: string) {
    if (!session) return;
    const controller = new AbortController();
    accessAbort.current?.abort();
    accessAbort.current = controller;
    setAccessBusy(true);
    setAccessError("");
    setError("");
    try {
      const { blob, receipt } = await api.previewUncertainty(
        job.id,
        {
          version: job.version,
          start_ms: scope.start,
          end_ms: scope.end,
          totp,
          reason: "Chroniony podgląd w sesji ręcznej korekty",
        },
        session.csrf_token,
        controller.signal,
      );
      if (controller.signal.aborted) return;
      const deadline = Number(receipt.split(".")[0]) * 1000;
      if (!Number.isFinite(deadline) || deadline <= wallClock())
        throw new Error("Dostęp do klipu wygasł.");
      const grant: Grant = {
        id: scope.id,
        segmentId: scope.segmentId,
        start: scope.start,
        end: scope.end,
        receipt,
        deadline,
        watched: false,
      };
      setGrants((items) => [
        ...items.filter((item) => item.id !== grant.id),
        grant,
      ]);
      activateClip(grant, storeClip(receipt, blob, deadline), scope);
    } catch (failure) {
      if (!controller.signal.aborted) {
        if (
          failure instanceof api.ApiError &&
          failure.status === 401 &&
          !session.synthetic_clip_review &&
          totp
        )
          setAccessError(failure.message);
        else if (failure instanceof api.ApiError && failure.status === 401)
          onUnauthorized();
        else
          setAccessError(
            failure instanceof Error ? failure.message : "Podgląd niedostępny.",
          );
      }
    } finally {
      if (!controller.signal.aborted) setAccessBusy(false);
    }
  }
  function stageRemoval(grant: Grant, selection = range) {
    const interval =
      selection && contains(grant, selection)
        ? selection
        : (protectedPlans.find((plan) => plan.id === grant.id) ?? grant);
    commit(
      applyPlan(
        history.present,
        {
          id: grant.id,
          start: interval.start,
          end: interval.end,
          operation: "remove",
        },
        masks.filter((mask) => mask.protectedId !== grant.id),
      ),
    );
  }
  function startVerification(
    segment: Segment,
    remove = false,
    previous?: Grant,
  ) {
    if (!session || !onJobUpdated || accessBusy) return;
    const activePlan = protectedPlans.find(
      (plan) => plan.id === clip?.grant.id,
    );
    if (
      !previous &&
      clip?.grant.segmentId === segment.id &&
      clip.grant.deadline > wallClock() &&
      (!range ||
        (contains(clip.grant, range) &&
          (!activePlan || contains(activePlan, range))))
    ) {
      if (remove) stageRemoval(clip.grant);
      return;
    }
    const position = inside(time, segment) ? time : segment.start;
    const planned = protectedPlans.find(
      (plan) =>
        plan.start < segment.end &&
        segment.start < plan.end &&
        (previous
          ? plan.id === previous.id
          : range
            ? contains(plan, range)
            : inside(position, plan)),
    );
    const plannedGrant = grants.find((grant) => grant.id === planned?.id);
    const target = previous ?? plannedGrant;
    const gap = freeInterval(segment, position, protectedPlans);
    const start =
      target?.start ?? Math.max(segment.start, range?.start ?? gap.start);
    const end =
      target?.end ??
      Math.min(segment.end, start + 30_000, range?.end ?? gap.end);
    if (end <= start) {
      setError("Wybierz zakres wewnątrz chronionego segmentu.");
      return;
    }
    const same =
      target ?? grants.find((item) => item.start === start && item.end === end);
    const decisionRange = planned ?? { start, end };
    if (
      protectedPlans.some(
        (plan) =>
          plan.id !== same?.id &&
          plan.start < decisionRange.end &&
          decisionRange.start < plan.end,
      )
    ) {
      setError(
        "Zakres nachodzi na zaplanowaną decyzję. Otwórz ją z panelu masek albo wybierz rozłączny zakres.",
      );
      return;
    }
    const scope = {
      start,
      end,
      id: same?.id ?? crypto.randomUUID(),
      segmentId: segment.id,
      remove,
      selection:
        planned && target && contains(target, planned) ? planned : undefined,
    };
    setError("");
    const cachedGrant = grants.find(
      (grant) =>
        grant.segmentId === segment.id &&
        grant.deadline > wallClock() &&
        contains(grant, scope) &&
        cachedClips.current.has(grant.receipt),
    );
    const cached = cachedGrant && cachedClips.current.get(cachedGrant.receipt);
    if (cachedGrant && cached) {
      const grant = { ...cachedGrant, id: scope.id };
      setGrants((items) => [
        ...items.filter((item) => item.id !== grant.id),
        grant,
      ]);
      activateClip(grant, cached.url, {
        ...scope,
        selection:
          scope.selection ??
          (grant.start !== start || grant.end !== end
            ? { start, end }
            : undefined),
      });
      return;
    }
    video.current?.pause();
    setAccessError("");
    setAccess(scope);
    if (session.synthetic_clip_review) void loadAccess(scope);
  }
  function selectSegment(segment: Segment) {
    setSelectedId(segment.id);
    seek(segment.start);
  }
  function sourceMask(segment: Segment, event?: ReviewEvent): Mask | null {
    const reference =
      event ??
      segment.events.find(
        (item) => item.start_ms <= time && time < item.end_ms,
      ) ??
      segment.events[0];
    if (!reference.bbox || !spatial(reference) || isProtected(reference))
      return null;
    const track = reference.track_id;
    // Raw diagnostic events retain the legacy single-event target.
    return {
      id: crypto.randomUUID(),
      kind: reference.kind as Mask["kind"],
      bbox: reference.bbox,
      start_ms: segment.start,
      end_ms: segment.end,
      ...(track && !track.startsWith("correction-") && !event
        ? { track_id: track }
        : { event_id: reference.id }),
    };
  }
  function update(mask: Mask, authorized?: Grant) {
    const found = masks.some((item) => item.id === mask.id);
    if (!found && masks.length >= MAX_MASKS) {
      setError("Osiągnięto limit korekt.");
      return;
    }
    setSelectedId(localKey(mask.id));
    const updated = found
      ? masks.map((item) => (item.id === mask.id ? mask : item))
      : [...masks, mask];
    if (mask.protectedId) {
      const grant =
        authorized ?? grants.find((item) => item.id === mask.protectedId);
      if (!grant || grant.deadline <= wallClock()) {
        setError("Odnów dostęp do chronionego zakresu.");
        return;
      }
      const interval =
        protectedPlans.find((plan) => plan.id === grant.id) ??
        (range && contains(grant, range) ? range : grant);
      commit(
        applyPlan(
          history.present,
          {
            id: grant.id,
            start: interval.start,
            end: interval.end,
            operation: "replace",
          },
          updated,
        ),
      );
    } else commit({ ...history.present, masks: updated });
  }
  function add(box?: api.ReviewBox) {
    if (!bounds) return;
    let grant = clip?.grant;
    const existing = protectedPlans.find((plan) => plan.id === grant?.id);
    if (clip && grant && existing && range && !contains(existing, range)) {
      if (
        !contains(grant, range) ||
        protectedPlans.some(
          (plan) =>
            plan.start < range.end &&
            range.start < plan.end &&
            !contains(plan, range),
        )
      ) {
        setError(
          "Wybierz zakres w obrębie jednej decyzji lub poza wcześniejszymi korektami.",
        );
        return;
      }
      const target = protectedPlans.find((plan) => contains(plan, range));
      const targetGrant = grants.find((item) => item.id === target?.id);
      if (targetGrant && targetGrant.receipt !== grant.receipt) {
        setError("Otwórz autoryzowany klip zapisany przy tej decyzji.");
        return;
      }
      grant = targetGrant ?? { ...grant, id: crypto.randomUUID() };
      setClip({ ...clip, grant });
      if (!targetGrant) setGrants((items) => [...items, grant!]);
    }
    const interval =
      grant &&
      (protectedPlans.find((plan) => plan.id === grant.id) ??
        (range && contains(grant, range) ? range : grant));
    const start =
      interval?.start ?? (box ? clampTime(time, 0, duration - 1) : 0);
    update(
      {
        id: crypto.randomUUID(),
        kind: "FACE",
        event_id: null,
        start_ms: start,
        end_ms:
          interval?.end ?? (box ? Math.min(duration, start + 3000) : duration),
        ...(grant ? { protectedId: grant.id } : {}),
        bbox: box ?? {
          x: 0,
          y: 0,
          width: Math.min(120, bounds.width),
          height: Math.min(120, bounds.height),
        },
      },
      grant,
    );
  }
  function maskFor(segment: Segment) {
    return (
      masks.find(
        (mask) =>
          localKey(mask.id) === segment.id ||
          (!!mask.track_id && mask.track_id === segment.events[0].track_id) ||
          segment.events.some((event) => mask.event_id === event.id),
      ) ?? sourceMask(segment)
    );
  }
  function geometry(id: string | null, box: api.ReviewBox) {
    if (!id) {
      add(box);
      return;
    }
    const segment = allSegments.find((item) => item.id === id);
    if (segment && protectedSegment(segment)) {
      if (
        clip?.grant.segmentId === segment.id &&
        clip.grant.deadline > wallClock()
      )
        add(box);
      else startVerification(segment);
      return;
    }
    const mask = segment && maskFor(segment);
    if (!mask || mask.operation === "remove") return;
    const at = clampTime(time, mask.start_ms, mask.end_ms - 1);
    const keys = mask.keyframes ?? [];
    if (
      keys.length &&
      keys.length >= 60 &&
      !keys.some((key) => key.at_ms === at)
    ) {
      setError("Osiągnięto limit 60 klatek kluczowych maski.");
      return;
    }
    update(
      keys.length
        ? {
            ...mask,
            keyframes: [
              ...keys.filter((key) => key.at_ms !== at),
              { at_ms: at, bbox: box },
            ].sort((a, b) => a.at_ms - b.at_ms),
          }
        : { ...mask, bbox: box },
    );
  }
  function keyframe() {
    if (!selected) return;
    const mask = maskFor(selected);
    if (
      !mask ||
      mask.operation === "remove" ||
      time < mask.start_ms ||
      time >= mask.end_ms
    )
      return;
    const keys = mask.keyframes ?? [];
    if (keys.length >= 60 || keys.some((key) => key.at_ms === time)) return;
    update({
      ...mask,
      keyframes: [
        ...keys,
        { at_ms: time, bbox: boxAt(mask.bbox, keys, time) },
      ].sort((a, b) => a.at_ms - b.at_ms),
    });
  }
  function trim(segment: Segment, edge: "start" | "end", value: number) {
    if (!Number.isFinite(value)) return;
    const mask = maskFor(segment);
    if (!mask) return;
    const grant = protectedPlans.find((item) => item.id === mask.protectedId);
    const start =
      edge === "start"
        ? clampTime(value, grant?.start ?? 0, mask.end_ms - 1)
        : mask.start_ms;
    const end =
      edge === "end"
        ? clampTime(value, start + 1, grant?.end ?? duration)
        : mask.end_ms;
    const edited = resizeTimedMask(mask, start, end);
    if ((edited.keyframes?.length ?? 0) > 60) {
      setError("Przed skróceniem usuń zbędną klatkę kluczową.");
      return;
    }
    update(edited);
  }
  function applyProtectedRange() {
    if (
      !clip ||
      !range ||
      !contains(clip.grant, range) ||
      clip.grant.deadline <= wallClock()
    )
      return;
    const plan = protectedPlans.find((item) => item.id === clip.grant.id);
    if (!plan) return;
    const updated = masks.flatMap((mask) => {
      if (mask.protectedId !== plan.id) return [mask];
      const start =
        mask.start_ms === plan.start
          ? range.start
          : Math.max(mask.start_ms, range.start);
      const end =
        mask.end_ms === plan.end ? range.end : Math.min(mask.end_ms, range.end);
      return end > start ? [resizeTimedMask(mask, start, end)] : [];
    });
    if (
      plan.operation === "replace" &&
      !updated.some((mask) => mask.protectedId === plan.id)
    ) {
      setError(
        "Wybrany zakres nie zawiera żadnej zaplanowanej maski zastępczej.",
      );
      return;
    }
    if (updated.some((mask) => (mask.keyframes?.length ?? 0) > 60)) {
      setError("Przed skróceniem usuń zbędną klatkę kluczową.");
      return;
    }
    commit(applyPlan(history.present, { ...plan, ...range }, updated));
    setRange(null);
  }
  function remove() {
    if (!selected || busy) return;
    if (protectedSegment(selected)) {
      startVerification(selected, true);
      return;
    }
    // A replacement may target an automatic mask; explicit removal must also suppress that source.
    const mask = maskFor(selected);
    if (!mask) return;
    if (
      masks.some((item) => item.id === mask.id) &&
      (mask.operation === "remove" || !(mask.event_id || mask.track_id))
    ) {
      const remaining = masks.filter((item) => item.id !== mask.id);
      const group = mask.protectedId;
      commit({
        masks: remaining,
        protectedPlans:
          group && !remaining.some((item) => item.protectedId === group)
            ? protectedPlans.filter((item) => item.id !== group)
            : protectedPlans,
      });
      setSelectedId(null);
    } else update({ ...mask, operation: "remove", keyframes: [] });
  }
  function save() {
    if (!dirty || busy || !session) return;
    if (protectedPlans.length) {
      const pending = protectedPlans.find(
        (plan) =>
          !grantReady(
            grants.find((grant) => grant.id === plan.id),
            wallClock(),
          ),
      );
      if (pending) {
        setError(
          `Przed zapisem obejrzyj chroniony zakres ${seconds(pending.start)} – ${seconds(pending.end)}. Otwórz go przy zaplanowanej korekcie.`,
        );
        return;
      }
      setError("");
      setBatchDialog(true);
    } else void mutate("save");
  }
  async function mutate(
    action: "save" | "approve" | "export",
    reason?: string,
  ) {
    if (
      !session ||
      busy ||
      (action === "save" && !dirty) ||
      (action !== "save" && dirty)
    )
      return;
    setBusy(true);
    setError("");
    try {
      let updated: api.Job;
      if (action === "save") {
        const ordinary = masks.filter((mask) => !mask.protectedId);
        const args = [
          job.id,
          job.version,
          ordinary,
          session.csrf_token,
        ] as const;
        if (protectedPlans.length && !reason) return;
        updated = protectedPlans.length
          ? await api.saveCorrections(...args, {
              protected_changes: protectedPayload(
                history.present,
                grants,
                wallClock(),
              ),
              protected_reason: reason,
              protected_acknowledged: true,
            })
          : await api.saveCorrections(...args);
        setBatchDialog(false);
      } else if (action === "approve")
        updated = await api.approveJob(job.id, job.version, session.csrf_token);
      else {
        const blob = await api.exportJob(
          job.id,
          job.version,
          session.csrf_token,
        );
        api.downloadBlob(
          blob,
          `reporterswatch-${job.id}-v${job.version}.${bounds ? "mp4" : "mp3"}`,
        );
        updated = await api.getJob(job.id);
      }
      setAck(false);
      onJobUpdated?.(updated);
    } catch (failure) {
      if (failure instanceof api.ApiError && failure.status === 401)
        onUnauthorized();
      else {
        setError(
          failure instanceof Error
            ? failure.message
            : "Operacja nie powiodła się.",
        );
        if (
          failure instanceof api.ApiError &&
          [409, 410].includes(failure.status)
        ) {
          try {
            onJobUpdated?.(await api.getJob(job.id));
          } catch {
            setError("Nie można odświeżyć wersji. Wróć do listy materiałów.");
          }
        }
      }
    } finally {
      setBusy(false);
    }
  }
  function shortcuts(event: KeyboardEvent<HTMLElement>) {
    if (
      access ||
      batchDialog ||
      (event.target as Element).closest(
        "input,textarea,select,[contenteditable=true]",
      )
    )
      return;
    const command = event.ctrlKey || event.metaKey;
    if (event.key === "Escape") {
      setDrawing(false);
      setSurfaceRevision((value) => value + 1);
      return;
    }
    if (command && ["z", "y", "s"].includes(event.key.toLowerCase())) {
      event.preventDefault();
      if (busy) return;
      if (event.key.toLowerCase() === "s") save();
      else step(event.key.toLowerCase() === "y" || event.shiftKey);
    } else if (event.key === "Delete") {
      event.preventDefault();
      remove();
    } else if (
      event.key === " " &&
      !(event.target as Element).closest("button,a,summary,[role=button]")
    ) {
      event.preventDefault();
      togglePlayback();
    }
  }
  function selectedGeometry(name: keyof api.ReviewBox, value: number) {
    if (!selected || !bounds || !Number.isFinite(value)) return;
    const mask = maskFor(selected);
    if (!mask) return;
    const box = {
      ...boxAt(mask.bbox, mask.keyframes, time),
      [name]: Math.round(value),
    };
    box.x = limit(box.x, 0, bounds.width - 1);
    box.y = limit(box.y, 0, bounds.height - 1);
    box.width = limit(box.width, 1, bounds.width - box.x);
    box.height = limit(box.height, 1, bounds.height - box.y);
    geometry(selected.id, box);
  }

  const shapes: SurfaceMask[] = [];
  const activeMasks = masks.filter(
    (mask) => mask.start_ms <= time && time < mask.end_ms,
  );
  for (const event of active) {
    if (!event.bbox) continue;
    const segment = eventToSegment.get(event.id);
    if (
      !segment ||
      (isProtected(event) &&
        protectedPlans.some((plan) => inside(time, plan))) ||
      activeMasks.some(
        (mask) =>
          mask.event_id === event.id ||
          (!!mask.track_id && mask.track_id === event.track_id),
      )
    )
      continue;
    const shape = {
      id: segment.id,
      label: segment.label,
      box: event.bbox,
      locked: isProtected(event) && clip?.grant.segmentId !== segment.id,
      planned: !!clip && !isProtected(event),
    };
    if (isProtected(event)) shapes.unshift(shape);
    else shapes.push(shape);
  }
  for (const mask of activeMasks) {
    if (mask.operation !== "remove")
      shapes.push({
        id: localKey(mask.id),
        label: `Maska lokalna ${kinds[mask.kind]}`,
        box: boxAt(mask.bbox, mask.keyframes, time),
        planned: dirty || !!clip,
      });
  }
  const selectedBox = existing
    ? boxAt(existing.bbox, existing.keyframes, time)
    : (selected?.events.find(
        (item) => item.start_ms <= time && time < item.end_ms,
      )?.bbox ?? selected?.events[0].bbox);
  const editable =
    !!selected && !protectedSegment(selected) && spatial(selected.events[0]);
  const list = allSegments.filter(
    (segment) =>
      segment.id === selectedId ||
      (segment.start <= time && time < segment.end),
  );
  const protectedRanges = allSegments.filter(protectedSegment);
  const activeGrant = grants.find((item) => item.id === clip?.grant.id);
  const playerProps = {
    controlsList: "nodownload",
    src: clip?.url ?? `/api${report.preview_url}`,
    onLoadedMetadata: (event: React.SyntheticEvent<HTMLMediaElement>) => {
      setReady(true);
      event.currentTarget.volume = volume;
      if (pendingTime.current !== null) {
        event.currentTarget.currentTime =
          (pendingTime.current - clipStart) / 1000;
        pendingTime.current = null;
      }
    },
    onError: () => {
      setReady(false);
      setPlaying(false);
      setPlayerError(true);
    },
    onPlay: () => setPlaying(true),
    onPause: () => setPlaying(false),
    onEnded: () => {
      setPlaying(false);
      if (clip) {
        setGrants((items) =>
          items.map((item) =>
            item.receipt === clip.grant.receipt
              ? { ...item, watched: true }
              : item,
          ),
        );
        if (video.current) video.current.currentTime = 0;
        setTime(clip.grant.start);
      }
    },
    onTimeUpdate: (event: React.SyntheticEvent<HTMLMediaElement>) => {
      const player = event.currentTarget;
      if (
        player.paused ||
        !(player instanceof HTMLVideoElement) ||
        !player.requestVideoFrameCallback
      )
        setTime(clipStart + Math.round(player.currentTime * 1000));
    },
    onSeeked: (event: React.SyntheticEvent<HTMLMediaElement>) =>
      setTime(clipStart + Math.round(event.currentTarget.currentTime * 1000)),
  };
  return (
    <section
      className="editor-workspace"
      data-expanded={expanded}
      aria-labelledby="review-heading"
      tabIndex={0}
      onKeyDown={shortcuts}
    >
      <header className="editor-top">
        <div>
          <h2 id="review-heading">Przegląd wersji roboczej</h2>
          <strong>{materialName(job)}</strong>
          <span className="editor-tag">
            v{job.version} · {statusLabels[job.status]}
          </span>
        </div>
        {session && (
          <div className="editor-actions" id="approval-heading">
            <h3 className="editor-visually-hidden">
              Akceptacja i eksport wersji {job.version}
            </h3>
            <button
              disabled={busy || !dirty}
              onClick={save}
              title={
                busy
                  ? "Trwa operacja na wersji"
                  : dirty
                    ? "Zapisz · Ctrl+S"
                    : "Brak korekt do zapisania"
              }
            >
              Zapisz wszystkie korekty
            </button>
            <label>
              <input
                type="checkbox"
                checked={ack}
                disabled={busy || dirty || !reviewable}
                onChange={(event) => setAck(event.target.checked)}
              />{" "}
              Przejrzałem bieżącą wersję {job.version} i akceptuję ją do
              eksportu.
            </label>
            <button
              disabled={busy || dirty || !ack || !reviewable}
              title={
                dirty
                  ? "Zapisz korekty przed zatwierdzeniem"
                  : !reviewable
                    ? "Do akceptacji potrzebny jest działający podgląd wersji w przeglądzie"
                    : !ack
                      ? "Potwierdź przejrzenie bieżącej wersji"
                      : undefined
              }
              onClick={() => void mutate("approve")}
            >
              Zatwierdź wersję {job.version}
            </button>
            <button
              disabled={
                busy ||
                dirty ||
                !job.export_available ||
                job.approved_version !== job.version
              }
              onClick={() => void mutate("export")}
              title={
                dirty
                  ? "Zapisz i zatwierdź korekty przed eksportem"
                  : !job.export_available
                    ? "Zatwierdź bieżącą wersję przed eksportem"
                    : undefined
              }
            >
              Eksportuj wersję {job.version}
            </button>
          </div>
        )}
        <button
          className="editor-tool"
          type="button"
          aria-pressed={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? "Zwykły widok" : "Rozszerz edytor"}
        </button>
      </header>
      {(dirty || busy) && (
        <div className="editor-status" role="status">
          {busy
            ? "Operacja w toku…"
            : "Niezapisane korekty. Nakładki są planem zmian. Dotychczasowe maski pozostają w obrazie do regeneracji."}
        </div>
      )}
      {clip && (
        <div className="editor-status editor-clip-status">
          <span>
            Chroniony oryginał · {seconds(clip.grant.start)} –{" "}
            {seconds(clip.grant.end)} · Podgląd bez dźwięku
            {activeGrant?.watched
              ? " · Klip odtworzony"
              : " · Odtwórz klip do końca przed zapisem"}
          </span>
          {range &&
            contains(clip.grant, range) &&
            protectedPlans.some((plan) => plan.id === clip.grant.id) && (
              <button
                type="button"
                className="editor-tool"
                onClick={applyProtectedRange}
              >
                Zastosuj zakres do korekty
              </button>
            )}
          <button
            className="editor-tool"
            type="button"
            onClick={() => closeClip(time)}
          >
            Wróć do wersji roboczej
          </button>
        </div>
      )}
      {(error || playerError) && (
        <p className="editor-status editor-error" role="alert">
          {error ||
            "Podgląd chroniony jest niedostępny. Brak podglądu oryginału."}
        </p>
      )}
      <div className="editor-main">
        <aside className="editor-tools" aria-label="Narzędzia edycji">
          <button
            className="editor-tool"
            title="Zaznacz maskę · Esc"
            aria-pressed={!drawing}
            onClick={() => setDrawing(false)}
          >
            Zaznacz
          </button>
          <button
            className="editor-tool"
            title="Przeciągnij po obrazie, aby narysować maskę"
            disabled={!bounds || busy || !ready}
            aria-pressed={drawing}
            onClick={() => {
              video.current?.pause();
              setDrawing(!drawing);
            }}
          >
            Rysuj
          </button>
          <button
            className="editor-tool"
            title="Usuń lub zweryfikuj · Delete"
            disabled={
              !selected || busy || (!editable && !protectedSegment(selected))
            }
            onClick={remove}
          >
            Usuń
          </button>
          <button
            className="editor-tool"
            title="Cofnij · Ctrl+Z"
            disabled={!history.past.length || busy}
            onClick={() => step(false)}
          >
            Cofnij
          </button>
          <button
            className="editor-tool"
            title="Ponów · Ctrl+Y"
            disabled={!history.future.length || busy}
            onClick={() => step(true)}
          >
            Ponów
          </button>
          <button
            type="button"
            className="editor-tool"
            disabled={!dirty || busy}
            onClick={() => {
              setHistory({ past: [], present: initial, future: [] });
              setAck(false);
              setError("");
              setSelectedId(null);
              setGrants([]);
              setRange(null);
              if (clip) closeClip(time);
            }}
          >
            Odrzuć zmiany
          </button>
        </aside>
        <div className="editor-monitor" ref={monitor}>
          <div className="editor-screen" data-audio={!bounds}>
            {bounds ? (
              <>
                <video
                  {...playerProps}
                  ref={video}
                  preload="metadata"
                  aria-label={
                    clip
                      ? "Chroniony fragment oryginału"
                      : "Chroniony podgląd wersji roboczej"
                  }
                />
                <div className="review-mask-overlay editor-canvas">
                  <MaskSurface
                    key={surfaceRevision}
                    bounds={bounds}
                    masks={shapes}
                    selected={selectedId}
                    drawing={drawing}
                    disabled={!ready || busy || playerError}
                    onSelect={setSelectedId}
                    onEditStart={() => video.current?.pause()}
                    onChange={geometry}
                    onLockedChange={(id) => {
                      const target = allSegments.find((item) => item.id === id);
                      if (target) startVerification(target);
                    }}
                    onCancel={() => setDrawing(false)}
                  />
                </div>
              </>
            ) : (
              <audio
                {...playerProps}
                ref={audio}
                controls
                aria-label="Chroniony podgląd wersji roboczej audio"
              />
            )}
          </div>
          <div className="editor-transport">
            <button
              className="editor-tool"
              disabled={!ready}
              onClick={togglePlayback}
              title={
                playerError
                  ? "Podgląd jest niedostępny"
                  : ready
                    ? "Odtwarzanie · Spacja"
                    : "Wczytywanie podglądu"
              }
            >
              {playing ? "Pauza" : "Odtwórz"}
            </button>
            <output>
              {seconds(time)} / {seconds(duration)}
            </output>
            <input
              type="range"
              min={clip?.grant.start ?? 0}
              max={clip ? clip.grant.end - 1 : duration}
              step={1}
              value={limit(
                time,
                clip?.grant.start ?? 0,
                clip ? clip.grant.end - 1 : duration,
              )}
              aria-label="Przewijanie odtwarzacza"
              aria-valuetext={seconds(time)}
              disabled={!ready}
              onChange={(event) => seek(event.currentTarget.valueAsNumber)}
            />
            <input
              className="editor-volume"
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={volume}
              aria-label="Głośność"
              disabled={!!clip}
              onChange={(event) => {
                const next = event.currentTarget.valueAsNumber;
                setVolume(next);
                const player = video.current ?? audio.current;
                if (player) player.volume = next;
              }}
            />
            {bounds && (
              <button
                className="editor-tool"
                type="button"
                onClick={() => {
                  const operation = document.fullscreenElement
                    ? document.exitFullscreen()
                    : monitor.current?.requestFullscreen?.();
                  void operation?.catch(() =>
                    setError("Pełny ekran jest niedostępny."),
                  );
                }}
              >
                Pełny ekran
              </button>
            )}
          </div>
        </div>
        <aside
          className="editor-properties"
          id="local-heading"
          aria-label="Maski i właściwości"
        >
          <div className="editor-properties-heading">
            <h3>Maski</h3>
            {bounds && (
              <button
                className="editor-tool"
                disabled={busy || playerError || masks.length >= MAX_MASKS}
                title={
                  playerError
                    ? "Podgląd obrazu jest potrzebny do wskazania obszaru maski"
                    : masks.length >= MAX_MASKS
                      ? "Osiągnięto limit korekt"
                      : undefined
                }
                onClick={() => add()}
              >
                Dodaj lokalną maskę
              </button>
            )}
          </div>
          {!bounds && <p>Korekty masek obrazu nie dotyczą pliku audio.</p>}
          {list
            .filter((segment) => spatial(segment.events[0]))
            .map((segment) => (
              <button
                key={segment.id}
                className="editor-mask-item"
                aria-pressed={segment.id === selectedId}
                onClick={() => {
                  setSelectedId(segment.id);
                  if (time < segment.start || time >= segment.end)
                    seek(segment.start);
                }}
              >
                {segment.label}{" "}
                <small>
                  {seconds(segment.start)} – {seconds(segment.end)}
                </small>
              </button>
            ))}
          {selectedBox && editable && existing?.operation !== "remove" && (
            <fieldset className="editor-fields" disabled={busy}>
              <legend>Wybrana maska</legend>
              <details className="editor-advanced">
                <summary>Zaawansowane współrzędne</summary>
                <div>
                  {(
                    [
                      ["x", "X (px)"],
                      ["y", "Y (px)"],
                      ["width", "Szerokość (px)"],
                      ["height", "Wysokość (px)"],
                    ] as const
                  ).map(([field, label]) => (
                    <label key={field}>
                      {label}
                      <input
                        type="number"
                        value={selectedBox[field]}
                        onChange={(event) =>
                          selectedGeometry(
                            field,
                            event.currentTarget.valueAsNumber,
                          )
                        }
                      />
                    </label>
                  ))}
                </div>
              </details>
              {selected &&
                (["start", "end"] as const).map((edge) => (
                  <label key={edge}>
                    {edge === "start" ? "Początek (s)" : "Koniec (s)"}
                    <input
                      type="number"
                      step={0.001}
                      value={selected[edge] / 1000}
                      onChange={(event) =>
                        trim(
                          selected,
                          edge,
                          event.currentTarget.valueAsNumber * 1000,
                        )
                      }
                    />
                  </label>
                ))}
              <button
                className="editor-tool"
                onClick={keyframe}
                title="Dodaj pozycję i rozmiar w bieżącym czasie"
                disabled={
                  !selected || time < selected.start || time >= selected.end
                }
              >
                Dodaj klatkę kluczową
              </button>
              <button
                className="editor-tool"
                aria-label={`Przesuń lokalną maskę ${existing ? masks.indexOf(existing) + 1 : 1} klawiszami strzałek`}
                onKeyDown={(event) => {
                  const delta = (
                    {
                      ArrowLeft: ["x", -1],
                      ArrowRight: ["x", 1],
                      ArrowUp: ["y", -1],
                      ArrowDown: ["y", 1],
                    } as const
                  )[event.key as "ArrowLeft"];
                  if (!delta) return;
                  event.preventDefault();
                  selectedGeometry(
                    delta[0],
                    selectedBox[delta[0]] +
                      delta[1] * (event.shiftKey ? 10 : 1),
                  );
                }}
              >
                Przesuń strzałkami
              </button>
              {existing?.keyframes?.map((key) => (
                <div key={key.at_ms} className="editor-keyframe">
                  <button
                    type="button"
                    className="editor-tool"
                    onClick={() => seek(key.at_ms)}
                  >
                    {seconds(key.at_ms)}
                  </button>
                  <button
                    type="button"
                    className="editor-tool"
                    aria-label={`Usuń klatkę kluczową ${seconds(key.at_ms)}`}
                    onClick={() =>
                      update({
                        ...existing,
                        bbox: selectedBox,
                        keyframes: existing.keyframes?.filter(
                          (item) => item !== key,
                        ),
                      })
                    }
                  >
                    ×
                  </button>
                </div>
              ))}
              {!!existing?.keyframes?.length && (
                <p>Sprawdź pokrycie obiektu między klatkami kluczowymi.</p>
              )}
            </fieldset>
          )}
          {protectedRanges.length > 0 && (
            <div className="editor-protected">
              <h4>Chronione przedziały</h4>
              {(protectedRanges.length <= 8
                ? protectedRanges
                : protectedRanges.filter((segment) => segment.id === selectedId)
              ).map((segment) => (
                <button
                  type="button"
                  className="editor-tool"
                  key={segment.id}
                  disabled={!session || accessBusy}
                  onClick={() => {
                    setSelectedId(segment.id);
                    startVerification(segment);
                  }}
                >
                  Zweryfikuj chroniony przedział {seconds(segment.start)} –{" "}
                  {seconds(segment.end)} ({seconds(segment.end - segment.start)}
                  )
                </button>
              ))}
              {protectedRanges.length > 8 && !protectedSegment(selected) && (
                <p>Wybierz przedział na osi czasu.</p>
              )}
            </div>
          )}
          {protectedPlans.map((plan) => {
            const grant = grants.find((item) => item.id === plan.id);
            const source = protectedRanges.find(
              (segment) => segment.id === grant?.segmentId,
            );
            return (
              <div key={plan.id} className="editor-pending-protected">
                <p>
                  {plan.operation === "remove"
                    ? "Zaplanowane usunięcie"
                    : "Zaplanowane zastąpienie"}{" "}
                  · {seconds(plan.start)} – {seconds(plan.end)}
                </p>
                {grant && source && !grantReady(grant, wallClock()) && (
                  <button
                    className="editor-tool"
                    type="button"
                    onClick={() => {
                      if (
                        clip?.grant.id === grant.id &&
                        grant.deadline > Date.now()
                      ) {
                        seek(grant.start);
                        return;
                      }
                      startVerification(source, false, grant);
                    }}
                  >
                    {grant.deadline <= wallClock()
                      ? "Odnów dostęp do klipu"
                      : "Otwórz klip do weryfikacji"}
                  </button>
                )}
                {grant && grantReady(grant, wallClock()) && source && (
                  <button
                    className="editor-tool"
                    type="button"
                    onClick={() => startVerification(source, false, grant)}
                  >
                    Wróć do chronionego zakresu
                  </button>
                )}
              </div>
            );
          })}
          {report.manual_verifications?.map((decision) => (
            <p key={decision.start_ms}>
              Rozstrzygnięcie ręczne · {seconds(decision.start_ms)} –{" "}
              {seconds(decision.end_ms)} ·{" "}
              {decision.boxes?.length || decision.timed_boxes?.length
                ? "Maski zastępcze"
                : "Pełna maska usunięta"}
            </p>
          ))}
        </aside>
      </div>
      <ReviewTimeline
        segments={allSegments}
        duration={duration}
        time={time}
        selected={selected ?? null}
        disabled={busy}
        onSelect={selectSegment}
        onSeek={seek}
        range={range}
        rangeMode={rangeMode}
        onToggleRange={() => {
          setRangeMode(!rangeMode);
          setRange(null);
        }}
        onRange={(value) => {
          setRange(value);
          setRangeMode(false);
          seek(value.start);
        }}
        audioOnly={!bounds}
        onTrim={trim}
        canTrim={(segment) =>
          !protectedSegment(segment) && spatial(segment.events[0])
        }
      />
      <ReviewDiagnostics
        report={report}
        selected={selected ?? null}
        onSeek={seek}
        onCorrect={(event) => {
          const segment = eventToSegment.get(event.id) ?? {
            id: event.id,
            start: event.start_ms,
            end: event.end_ms,
            events: [event],
            lane: "FACE",
            label: kinds[event.kind],
          };
          const mask = sourceMask(
            { ...segment, start: event.start_ms, end: event.end_ms },
            event,
          );
          if (mask) {
            seek(event.start_ms);
            update(mask);
          }
        }}
        canCorrect={(event) =>
          !busy &&
          !isProtected(event) &&
          spatial(event) &&
          !masks.some((mask) => mask.event_id === event.id)
        }
        disabled={busy}
      />
      {access && (
        <EditorDialog
          title="Dostęp do chronionego fragmentu"
          onClose={() => {
            accessAbort.current?.abort();
            setAccessBusy(false);
            setAccess(null);
          }}
        >
          <p>
            {seconds(access.start)} – {seconds(access.end)} · podgląd bez
            dźwięku
          </p>
          {accessError && <p role="alert">{accessError}</p>}
          {session?.synthetic_clip_review ? (
            <>
              {accessBusy ? (
                <p role="status">Otwieranie chronionego klipu…</p>
              ) : (
                <button type="button" onClick={() => void loadAccess(access)}>
                  Ponów podgląd
                </button>
              )}
            </>
          ) : (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                const fields = new FormData(event.currentTarget);
                const totp = String(fields.get("totp"));
                event.currentTarget.reset();
                void loadAccess(access, totp);
              }}
            >
              <label>
                Świeży kod TOTP{" "}
                <input
                  name="totp"
                  type="password"
                  autoComplete="one-time-code"
                  inputMode="numeric"
                  required
                  pattern="[0-9]{6}"
                  disabled={accessBusy}
                />
              </label>
              <button disabled={accessBusy}>Otwórz chroniony fragment</button>
            </form>
          )}
          <button
            type="button"
            className="editor-tool"
            onClick={() => {
              accessAbort.current?.abort();
              setAccessBusy(false);
              setAccess(null);
            }}
          >
            Anuluj
          </button>
        </EditorDialog>
      )}
      {batchDialog && (
        <SaveSessionDialog
          plans={protectedPlans}
          ordinary={ordinaryChanges(
            initial.masks,
            masks.filter((mask) => !mask.protectedId),
          )}
          busy={busy}
          error={error}
          onSave={(reason) => void mutate("save", reason)}
          onClose={() => {
            if (!busy) {
              setBatchDialog(false);
              setError("");
            }
          }}
        />
      )}
    </section>
  );
}
