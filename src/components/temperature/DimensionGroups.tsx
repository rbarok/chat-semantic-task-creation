import { useMemo } from "react";

import type {
  CompanySentiment,
  DimensionsPage,
  PulseDimension,
  TimeseriesPoint,
} from "../../hooks/useTemperature";
import { formatDimensionValue, pointValue, pct } from "./format";

function GaugePanel({
  dimension,
  value,
}: {
  dimension: PulseDimension;
  value: number | null | undefined;
}) {
  const width =
    dimension.format === "percent" && value !== null && value !== undefined
      ? `${Math.round(value * 100)}%`
      : "0%";
  return (
    <div className="temp-gauge" title={dimension.leadership_use}>
      <div className="temp-gauge__head">
        <span>{dimension.label}</span>
        <span>{formatDimensionValue(dimension, value)}</span>
      </div>
      {dimension.format === "percent" ? (
        <div className="temp-gauge__track">
          <div className="temp-gauge__fill" style={{ width }} />
        </div>
      ) : null}
      <p className="temp-gauge__hint">{dimension.description}</p>
    </div>
  );
}

export function DimensionGroups({
  dimensions,
  point,
  efficiency,
}: {
  dimensions: DimensionsPage;
  point: TimeseriesPoint | null;
  efficiency: Record<string, number | null | undefined>;
}) {
  const gaugeDimensions = dimensions.dimensions.filter((d) => d.status === "live" && d.format === "percent");
  const efficiencyDimensions = dimensions.dimensions.filter(
    (d) => d.category === "human_alignment" && d.status === "live",
  );
  const plannedDimensions = dimensions.dimensions.filter((d) => d.status === "planned");

  const byCategory = useMemo(() => {
    const groups = new Map<string, PulseDimension[]>();
    for (const dimension of gaugeDimensions) {
      const items = groups.get(dimension.category) ?? [];
      items.push(dimension);
      groups.set(dimension.category, items);
    }
    return groups;
  }, [gaugeDimensions]);

  return (
    <>
      {Array.from(byCategory.entries()).map(([category, items]) => (
        <section key={category} className="temp-dimension-group">
          <h3>{dimensions.categories[category] ?? category}</h3>
          <div className="temp-gauges">
            {items.map((dimension) => (
              <GaugePanel
                key={dimension.key}
                dimension={dimension}
                value={point ? pointValue(point, dimension.key) : null}
              />
            ))}
          </div>
        </section>
      ))}

      <div className="temp-efficiency">
        <h3>{dimensions.categories.human_alignment ?? "Human alignment"}</h3>
        <p className="temp-muted temp-efficiency__intro">
          How mood and human decisions align — from Review actions, judge signals, and queue state.
        </p>
        <dl className="temp-efficiency__grid">
          {efficiencyDimensions.map((dimension) => (
            <div key={dimension.key}>
              <dt title={dimension.leadership_use}>{dimension.label}</dt>
              <dd>{formatDimensionValue(dimension, efficiency[dimension.key])}</dd>
            </div>
          ))}
        </dl>
      </div>

      {plannedDimensions.length > 0 ? (
        <section className="temp-sentiment-map">
          <h3>Sentiment map — coming next</h3>
          <p className="temp-muted">
            Additional leadership signals already defined in the model; buckets will light up as integrator
            coverage expands.
          </p>
          <ul className="temp-sentiment-map__list">
            {plannedDimensions.map((dimension) => (
              <li key={dimension.key}>
                <strong>{dimension.label}</strong>
                <span>{dimension.leadership_use}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}

export function CompanySentimentBanner({
  sentiment,
  isOrgView,
}: {
  sentiment: CompanySentiment | null;
  isOrgView: boolean;
}) {
  if (!isOrgView || !sentiment) {
    return null;
  }
  return (
    <section className={`temp-company temp-company--${sentiment.posture}`}>
      <div className="temp-company__head">
        <h3>Company sentiment</h3>
        <span className="pill pill--accent">{sentiment.posture}</span>
      </div>
      <p>{sentiment.summary}</p>
      <dl className="temp-company__stats">
        <div>
          <dt>Active arcs</dt>
          <dd>{sentiment.session_count}</dd>
        </div>
        <div>
          <dt>Themes in motion</dt>
          <dd>{sentiment.active_theme_count}</dd>
        </div>
        <div>
          <dt>Avg confidence</dt>
          <dd>{pct(sentiment.averages.confidence)}</dd>
        </div>
        <div>
          <dt>Avg risk vigilance</dt>
          <dd>{pct(sentiment.averages.fear)}</dd>
        </div>
      </dl>
    </section>
  );
}
