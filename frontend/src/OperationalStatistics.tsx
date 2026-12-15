export default function OperationalStatistics({
  statistics,
}: {
  statistics?: Record<string, unknown>;
}) {
  if (!statistics) return <p>Statystyki będą dostępne po przetwarzaniu.</p>;
  const labels = [
    ["face_count", "Zdarzenia twarzy"],
    ["plate_count", "Zdarzenia tablic"],
    ["text_count", "Zdarzenia tekstu"],
    ["audio_pii_count", "Redakcje mowy"],
    ["voice_count", "Transformacje głosu"],
  ] as const;
  return (
    <section className="operational-stats" aria-labelledby="stats-heading">
      <h3 id="stats-heading">Statystyki operacyjne</h3>
      <p>
        Rzeczywiste liczby zdarzeń, nie unikalnych osób ani pomiar
        recall/skuteczności.
      </p>
      <dl>
        {labels.map(([key, label]) => (
          <div key={key}>
            <dt>{label}</dt>
            <dd>
              {typeof statistics[key] === "number"
                ? String(statistics[key])
                : "brak danych"}
            </dd>
          </div>
        ))}
        <div>
          <dt>Czas przetwarzania</dt>
          <dd>
            {typeof statistics.processing_ms === "number"
              ? `${(statistics.processing_ms / 1000).toFixed(2)} s`
              : "brak pomiaru"}
          </dd>
        </div>
      </dl>
    </section>
  );
}
