// główny panel planowania trasy
import { getCharacteristicRoutePoints } from "../utils/points";
import { SearchInput } from "./SearchInput";

function RoutePointInput({ onRemove, removeLabel, ...searchProps }) {
  if (!onRemove) return <SearchInput {...searchProps} />;

  return (
    <div className="waypoint-row">
      <SearchInput {...searchProps} />
      <button
        type="button"
        className="waypoint-remove"
        aria-label={removeLabel}
        onClick={onRemove}
      >
        ×
      </button>
    </div>
  );
}

const LIMIT_NAMES = {
  max_distance_km: "Maksymalny dystans",
  max_time_min: "Maksymalny czas",
  max_elevation_loss_m: "Maksymalna suma zejść",
  max_elevation_gain_m: "Maksymalna suma podejść",
  absolute_max_slope_percent: "Maksymalne nachylenie",
  max_difficulty: "Maksymalna trudność",
  max_consecutive_steep_m: "Maksymalny ciąg stromych odcinków",
  max_acceptable_detour_ratio: "Maksymalny współczynnik objazdu",
};

const limitNumber = new Intl.NumberFormat("pl-PL", { maximumSignificantDigits: 9 });

export function PlannerPanel({
  loadingGraph,
  loadingRoutes,
  startSearch,
  endSearch,
  activeSearch,
  filteredStartNodes,
  filteredEndNodes,
  waypoints,
  waypointSuggestions,
  canAppendRoutePoint,
  onAppendRoutePoint,
  onWaypointFocus,
  onWaypointChange,
  onRemoveRoutePoint,
  criterion,
  routeResult,
  onStartFocus,
  onEndFocus,
  onBlurSearch,
  onStartSearchChange,
  onEndSearchChange,
  onStartSelect,
  onEndSelect,
  onCriterionChange,
  canPersonalize,
  personalizationEnabled,
  onPersonalizationChange,
  onCalculateRoute,
  onAddFavorite,
}) {
  const algorithmRoutes =
    routeResult?.routes?.length > 0 ? routeResult.routes : routeResult ? [routeResult] : [];

  return (
    <div className="planner-panel">
      {loadingGraph && <p>Ładowanie punktów mapy...</p>}
      <p className="profile-field-help">
        Planer pomija odcinki oznaczone jako sezonowe lub z warunkami dostępu,
        niezależnie od daty. Dane OSM nie potwierdzają bieżącego otwarcia szlaków.
      </p>

      <RoutePointInput
        label="A"
        value={startSearch}
        suggestions={filteredStartNodes}
        isActive={activeSearch === "start"}
        onFocus={onStartFocus}
        onBlur={onBlurSearch}
        onChange={onStartSearchChange}
        onSelect={onStartSelect}
        onRemove={waypoints.length > 0 ? () => onRemoveRoutePoint("start") : undefined}
        removeLabel="Usuń punkt startowy"
      />

      {waypoints.map((point, index) => (
        <RoutePointInput
          key={point.key}
          label={`Punkt pośredni ${index + 1}`}
          value={point.search}
          suggestions={waypointSuggestions}
          isActive={activeSearch === point.key}
          onFocus={() => onWaypointFocus(point.key)}
          onBlur={onBlurSearch}
          onChange={(value) => onWaypointChange(point.key, "", value)}
          onSelect={(selected) => onWaypointChange(point.key, selected.id, selected.name)}
          onRemove={() => onRemoveRoutePoint(point.key)}
          removeLabel={`Usuń punkt pośredni ${index + 1}`}
        />
      ))}

      <RoutePointInput
        label="B"
        value={endSearch}
        suggestions={filteredEndNodes}
        isActive={activeSearch === "end"}
        onFocus={onEndFocus}
        onBlur={onBlurSearch}
        onChange={onEndSearchChange}
        onSelect={onEndSelect}
        onRemove={waypoints.length > 0 ? () => onRemoveRoutePoint("end") : undefined}
        removeLabel="Usuń punkt docelowy"
      />

      <button
        type="button"
        className="secondary-button"
        onClick={onAppendRoutePoint}
        disabled={!canAppendRoutePoint}
      >
        Dodaj kolejny punkt
      </button>

      <label className="criterion-label">
        Kryterium trasy
        <select value={criterion} onChange={(event) => onCriterionChange(event.target.value)}>
          <option value="time">Najszybsza trasa</option>
          <option value="distance">Najkrótsza trasa</option>
          <option value="elevation">Najmniejsze podejście</option>
          <option value="difficulty">Najłatwiejsza trasa</option>
        </select>
      </label>

      {canPersonalize && (
        <label className="criterion-label">
          <span>
            <input type="checkbox" checked={personalizationEnabled}
              onChange={(event) => onPersonalizationChange(event.target.checked)} />
            Uwzględnij mój profil w Custom
          </span>
        </label>
      )}

      <button className="primary-button" onClick={onCalculateRoute} disabled={loadingRoutes}>
        Wyznacz trasę
      </button>

      {routeResult && (
        <div className="route-result">
          <h2>Wyniki algorytmów</h2>

          <div className="algorithm-legend">
            {algorithmRoutes.map((route) => (
              <div key={route.algorithm} className="algorithm-legend-item">
                <span className={`algorithm-dot algorithm-${route.algorithm}`} />
                <span>{route.label || route.algorithm}</span>
              </div>
            ))}
          </div>

          <div className="algorithm-comparison">
            {algorithmRoutes.map((route) => (
              <article key={route.algorithm} className="algorithm-card">
                <h3>{route.label || route.algorithm}</h3>
                {route.warnings?.length > 0 && (
                  <div className="route-data-warnings" role="status">
                    <strong>Uwagi do trasy</strong>
                    <ul>{route.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
                  </div>
                )}
                {route.recommendationStatus === "difficult_route" && (
                  <div className="difficult-route-notice">
                    <strong>Wariant awaryjny</strong>
                    <p>{route.message}</p>
                  </div>
                )}

                {route.recommendationStatus === "unpersonalized" && (
                  <div className="unpersonalized-route">
                    <strong>Tryb ogólny — bez profilu użytkownika</strong>
                    <p>{route.message}</p>
                  </div>
                )}
                <p>Dystans: {Number(route.distance || 0).toFixed(1)} km</p>
                <p>Czas: {Number(route.time || 0).toFixed(0)} min</p>
                <p>Przewyższenie: {Number(route.elevation || 0).toFixed(0)} m</p>
                <p>
                  Trudność średnia: {Number(route.difficulty || 0).toFixed(2)}
                  {route.totals?.difficulty_known === false && " (dane częściowo zastępcze)"}
                </p>

                {route.metrics?.execution_time_ms !== undefined && (
                  <p>
                    Czas obliczeń: {Number(route.metrics.execution_time_ms).toFixed(2)} ms
                  </p>
                )}
                {route.metrics?.visited_nodes !== undefined && (
                  <p>Odwiedzone węzły: {route.metrics.visited_nodes}</p>
                )}
                {route.metrics?.analyzed_edges !== undefined && (
                  <p>Przeanalizowane krawędzie: {route.metrics.analyzed_edges}</p>
                )}
                {route.metrics?.queue_pushes !== undefined && (
                  <p>Dodania do kolejki: {route.metrics.queue_pushes}</p>
                )}
                {route.totals?.max_slope_percent !== undefined && (
                  <p>
                    Maksymalne nachylenie: {" "}
                    {Number(route.totals.max_slope_percent).toFixed(1)}%
                  </p>
                )}
                {route.totals?.shelters_count !== undefined && (
                  <p>Schroniska w pobliżu trasy (do 350 m): {route.totals.shelters_count}</p>
                )}

                {route.visitedShelters?.length > 0 && (
                  <p>Odwiedzone schroniska: {route.visitedShelters.map(({ id, name }) => name || id).join(", ")}</p>
                )}

                {route.profileEvaluation?.experience_level && (
                  <div className="profile-evaluation">
                    <p>
                      Profil: {route.profileEvaluation.experience_level}
                      {Object.keys(route.profileEvaluation.custom_limits ?? {}).length > 0 && " · własne limity"}
                    </p>
                    {Object.keys(route.profileEvaluation.constraint_checks ?? {}).length > 0 && (
                      <ul>
                        {Object.entries(route.profileEvaluation.constraint_checks).map(([key, check]) => (
                          <li key={key}>
                            {LIMIT_NAMES[key]}: {check.met ? "spełniony" : "przekroczony"}.
                            {" "}{limitNumber.format(check.actual)} {check.unit}
                            {" / "}{limitNumber.format(check.limit)} {check.unit}
                            {!check.met && ` (nadmiar ${limitNumber.format(check.excess)} ${check.unit})`}
                          </li>
                        ))}
                      </ul>
                    )}
                    <p>
                      Dopasowanie profilu: {" "}
                      {Number(
                        route.profileEvaluation.profile_match_score || 0,
                      ).toFixed(0)}
                      /100
                    </p>
                    <p>
                      Status: {route.recommendationStatus === "difficult_route"
                        ? "wymagania niespełnione"
                        : route.profileEvaluation.assessment_complete === false
                        ? "wstępna ocena — niepełne dane trasy"
                        : "trasa rekomendowana"}
                    </p>
                    {route.profileEvaluation.shelter_preference_enabled && (
                      <p>
                        Preferencja schronisk: {" "}
                        {route.profileEvaluation.shelter_preference_matched
                          ? "uwzględniona"
                          : "brak wariantu przez schronisko w przyjętych limitach"}
                      </p>
                    )}
                  </div>
                )}

                <button
                  type="button"
                  className="secondary-button"
                  aria-label={`Zapisz wariant ${route.label || route.algorithm} do ulubionych`}
                  onClick={() => onAddFavorite(route)}
                >
                  Zapisz do ulubionych
                </button>
              </article>
            ))}
          </div>

          <h3>Przebieg trasy · {routeResult.label}</h3>

          {getCharacteristicRoutePoints(routeResult.routeNodes || []).length > 0 ? (
            <ol>
              {getCharacteristicRoutePoints(routeResult.routeNodes || []).map((node, index) => (
                <li key={node.id || `${node.name}-${index}`}>{node.name}</li>
              ))}
            </ol>
          ) : (
            <p>Brak punktów charakterystycznych na tej trasie.</p>
          )}
        </div>
      )}
    </div>
  );
}
