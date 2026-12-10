import { useEffect, useMemo, useRef, useState } from "react";
import "leaflet/dist/leaflet.css";
import "./App.css";

import {
  fetchRoute,
  fetchFavorites,
  deleteFavoriteRoute,
  getCurrentUser,
  logoutUser,
  getUserProfile,
  loginUser,
  registerUser,
  saveFavoriteRoute,
  updateUserProfile,
} from "./api/hikeupApi";
import { AuthModal } from "./components/AuthModal";
import { FavoriteRoutes } from "./components/FavoriteRoutes";
import { Header } from "./components/Header";
import { PlannerPanel } from "./components/PlannerPanel";
import { RouteMap } from "./components/RouteMap";
import { Tabs } from "./components/Tabs";
import { useMapData } from "./hooks/useMapData";
import { useScrollTopButton } from "./hooks/useScrollTopButton";
import {
  createPointMap,
  filterPoints,
  getPointName,
  getUniqueSortedPoints,
  normalizePointList,
  ROUTE_CRITERION_LABELS,
} from "./utils/points";

const DEFAULT_EXPERIENCE_LEVEL = "intermediate";
const EXPERIENCE_LEVELS = {
  beginner: {
    label: "Początkujący",
    description: "Preferuje łatwiejsze trasy o mniejszych nachyleniach i przewyższeniach.",
  },
  intermediate: {
    label: "Średniozaawansowany",
    description: "Preferuje zrównoważone trasy o umiarkowanej trudności.",
  },
  advanced: {
    label: "Zaawansowany",
    description: "Dopuszcza wymagające technicznie trasy i większe przewyższenia.",
  },
};
const MAX_WAYPOINTS = 5;
const CUSTOM_LIMIT_FIELDS = [
  { key: "max_distance_km", label: "Maksymalny dystans (km)", min: 0, max: 1000, step: "any" },
  { key: "max_time_min", label: "Maksymalny czas (min)", min: 0, max: 14400 },
  { key: "max_elevation_loss_m", label: "Maksymalna suma zejść (m)", min: 0, max: 10000 },
  { key: "max_elevation_gain_m", label: "Maksymalna suma podejść (m)", min: 1, max: 10000 },
  { key: "absolute_max_slope_percent", label: "Maksymalne nachylenie (%)", min: 5, max: 100 },
  { key: "max_difficulty", label: "Maksymalna trudność SAC (1–6)", min: 1, max: 6 },
];

const DEFAULT_ROUTE_CRITERION = "time";

function parseFavoritePath(path) {
  if (typeof path !== "string") return path;
  try {
    return JSON.parse(path);
  } catch {
    return null;
  }
}

const ROUTE_PREFERENCE_ALIASES = new Map([
  ["najkrótsza", "distance"], ["najkrotsza", "distance"], ["shortest", "distance"],
  ["najszybsza", "time"], ["fastest", "time"],
  ["najłatwiejsza", "difficulty"], ["najlatwiejsza", "difficulty"],
  ["easy", "difficulty"], ["easiest", "difficulty"],
  ["najmniejsze przewyższenie", "elevation"], ["najmniejsze przewyzszenie", "elevation"],
]);

function normalizeRoutePreference(preference) {
  if (typeof preference !== "string") return "";
  const key = preference.trim().toLowerCase();
  return ROUTE_PREFERENCE_ALIASES.get(key) ?? (Object.hasOwn(ROUTE_CRITERION_LABELS, key) ? key : "");
}

function App() {
  const [showUserPanel, setShowUserPanel] = useState(false);
  const [personalizationEnabled, setPersonalizationEnabled] = useState(true);
  const [profile, setProfile] = useState({
    age_years: "",
    experience_level: DEFAULT_EXPERIENCE_LEVEL,
    route_preference: "",
    prefer_shelters: false,
    custom_limits: {},
  });
  const [profileMessage, setProfileMessage] = useState("");

  const plannerRef = useRef(null);
  const showScrollTop = useScrollTopButton();
  const { graph, searchPoints, loadingGraph } = useMapData();

  const [activeTab, setActiveTab] = useState("plan");
  const [startId, setStartId] = useState("");
  const [endId, setEndId] = useState("");
  const [waypoints, setWaypoints] = useState([]);
  const nextWaypointKey = useRef(0);
  const [startSearch, setStartSearch] = useState("");
  const [endSearch, setEndSearch] = useState("");
  const [activeSearch, setActiveSearch] = useState(null);
  const [criterion, setCriterion] = useState(DEFAULT_ROUTE_CRITERION);
  const criterionChosen = useRef(false);
  const [routeResult, setRouteResult] = useState(null);
  const [loadingRoutes, setLoadingRoutes] = useState(false);
  const [favoriteRoutes, setFavoriteRoutes] = useState([]);
  const [favoritePreview, setFavoritePreview] = useState(null);

  const [showAuthModal, setShowAuthModal] = useState(false);
  const [authMode, setAuthMode] = useState("login");
  const [user, setUser] = useState(null);
  const [restoringSession, setRestoringSession] = useState(true);
  const [preferenceReadyFor, setPreferenceReadyFor] = useState(null);
  const userId = user?.id;
  const loadingRoutePreference = restoringSession || (userId != null && preferenceReadyFor !== userId);
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [registerName, setRegisterName] = useState("");
  const [registerEmail, setRegisterEmail] = useState("");
  const [registerPassword, setRegisterPassword] = useState("");
  const [authMessage, setAuthMessage] = useState("");

  useEffect(() => {
    window.scrollTo(0, 0);
  }, []);

  useEffect(() => {
    let cancelled = false;
    getCurrentUser().then((data) => {
      if (!cancelled) setUser(data.user);
    }).catch(() => {}).finally(() => {
      if (!cancelled) setRestoringSession(false);
    });
    const clearSession = () => {
      setUser(null);
      criterionChosen.current = false;
      setCriterion(DEFAULT_ROUTE_CRITERION);
      setPreferenceReadyFor(null);
      setFavoriteRoutes([]);
      setFavoritePreview(null);
      setShowUserPanel(false);
      setRouteResult(null);
    };
    window.addEventListener("hikeup:session-expired", clearSession);
    return () => {
      cancelled = true;
      window.removeEventListener("hikeup:session-expired", clearSession);
    };
  }, []);

  useEffect(() => {
    if (userId == null) return;

    let cancelled = false;
    getUserProfile().then((data) => {
      if (!cancelled && !criterionChosen.current) {
        setCriterion(normalizeRoutePreference(data.route_preference) || DEFAULT_ROUTE_CRITERION);
      }
    }).catch((error) => {
      if (!cancelled) console.error("Could not load route preference:", error);
    }).finally(() => {
      if (!cancelled) setPreferenceReadyFor(userId);
    });

    return () => { cancelled = true; };
  }, [userId]);

  useEffect(() => {
    let cancelled = false;
    if (user) {
      fetchFavorites().then((data) => {
        if (!cancelled) setFavoriteRoutes(data.favorites.map((route) => {
          const path = parseFavoritePath(route.path);
          return {
            id: route.id, userId: user.id, name: route.route_name,
            distance: Number(route.distance_km), time: path?.time_min ?? route.time_min,
            elevation: path?.elevation_gain_m ?? route.elevation_gain_m,
            criterion: route.criterion, path,
            startPointName: route.start_point_name, endPointName: route.end_point_name,
          };
        }));
      }).catch((error) => {
        if (!cancelled) setAuthMessage(error.message);
      });
    }
    return () => { cancelled = true; };
  }, [user]);

  const nodes = useMemo(() => normalizePointList(graph.nodes), [graph.nodes]);
  const edges = useMemo(
    () => (Array.isArray(graph.edges) ? graph.edges : Object.values(graph.edges || {})),
    [graph.edges],
  );
  const nodeById = useMemo(() => createPointMap(nodes), [nodes]);
  const allSearchPoints = useMemo(() => {
    const source = searchPoints.length > 0 ? searchPoints : nodes;
    return getUniqueSortedPoints(source);
  }, [searchPoints, nodes]);

  const filteredStartNodes = useMemo(
    () => filterPoints(allSearchPoints, startSearch),
    [allSearchPoints, startSearch],
  );
  const filteredEndNodes = useMemo(
    () => filterPoints(allSearchPoints, endSearch),
    [allSearchPoints, endSearch],
  );

  function openLoginModal(message = "") {
    setShowAuthModal(true);
    setAuthMode("login");
    setAuthMessage(message);
  }

  function closeAuthModal() {
    setShowAuthModal(false);
    setAuthMessage("");
  }

  function handleModeChange(mode) {
    setAuthMode(mode);
    setAuthMessage("");
  }

  function selectStartPoint(point) {
    setRouteResult(null);
    setStartId(point.id);
    setStartSearch(getPointName(point));
    setActiveSearch(null);
  }

  function selectEndPoint(point) {
    setRouteResult(null);
    setEndId(point.id);
    setEndSearch(getPointName(point));
    setActiveSearch(null);
  }

  function makeWaypoint(point) {
    return {
      key: nextWaypointKey.current++,
      id: point?.id || "",
      search: point ? getPointName(point) : "",
    };
  }

  function appendRoutePoint(point) {
    if (endId) {
      if (waypoints.length >= MAX_WAYPOINTS || point?.id === endId) return;
      const previousEnd = makeWaypoint({ id: endId, name: endSearch });
      setWaypoints((current) => [...current, previousEnd]);
    }

    setEndId(point?.id || "");
    setEndSearch(point ? getPointName(point) : "");
    setActiveSearch(null);
    setRouteResult(null);
  }

  function updateWaypoint(key, id, search) {
    setWaypoints((current) => current.map((point) =>
      point.key === key ? { ...point, id, search } : point,
    ));
    setActiveSearch(id ? null : key);
    setRouteResult(null);
  }

  function removeRoutePoint(key) {
    if (waypoints.length === 0) return;

    if (key === "start") {
      const [nextStart, ...remaining] = waypoints;
      setStartId(nextStart.id);
      setStartSearch(nextStart.search);
      setWaypoints(remaining);
    } else if (key === "end") {
      const nextEnd = waypoints.at(-1);
      setEndId(nextEnd.id);
      setEndSearch(nextEnd.search);
      setWaypoints(waypoints.slice(0, -1));
    } else {
      setWaypoints(waypoints.filter((point) => point.key !== key));
    }

    setActiveSearch(null);
    setRouteResult(null);
  }

  function scrollToPlanner() {
    plannerRef.current?.scrollIntoView({ behavior: "smooth" });
  }

  function selectCriterion(value) {
    criterionChosen.current = true;
    setCriterion(value);
  }

  async function calculateRoute(options = {}) {
    if (loadingRoutePreference) return;
    const selectedStartId = options?.startOverride || startId;
    const selectedEndId = options?.endOverride || endId;
    const selectedWaypoints = options.waypointsOverride ?? waypoints.map((point) => point.id);

    if (!selectedStartId || !selectedEndId) {
      alert("Wybierz punkt A i punkt B z listy podpowiedzi albo klikając marker na mapie.");
      return;
    }

    if (selectedWaypoints.some((id) => !id)) {
      alert("Wybierz wszystkie punkty pośrednie z listy albo usuń puste pola.");
      return;
    }

    const itinerary = [selectedStartId, ...selectedWaypoints, selectedEndId];
    if (itinerary.some((id, index) => index > 0 && id === itinerary[index - 1])) {
      alert("Kolejne punkty trasy muszą być różne.");
      return;
    }

    setLoadingRoutes(true);

    function normalizePositions(positionsSource, fallbackNodes = []) {
      const source =
        Array.isArray(positionsSource) && positionsSource.length > 0
          ? positionsSource
          : fallbackNodes;

      return source
        .map((point) => {
          if (Array.isArray(point)) {
            return [Number(point[0]), Number(point[1])];
          }

          return [
            Number(point.lat ?? point.latitude),
            Number(point.lng ?? point.lon ?? point.longitude),
          ];
        })
        .filter(([lat, lng]) => Number.isFinite(lat) && Number.isFinite(lng));
    }

    function normalizeAlgorithmRoute(route) {
      const routeNodes = route.path || [];

      return {
        algorithm: route.algorithm || "dijkstra",
        label: route.label || route.algorithm || "Trasa",
        pathIds: route.path_ids || routeNodes.map((node) => node.id),
        routeNodes,
        positions: normalizePositions(route.positions, routeNodes),
        distance: Number(route.total_distance_km || 0),
        time: Number(route.total_time_min || 0),
        elevation: Number(route.total_elevation_gain_m || 0),
        difficulty: Number(route.total_difficulty || 0),
        routeWeight: Number(route.route_weight || 0),
        criterion: route.criterion || criterion,
        metrics: route.metrics || {},
        totals: route.totals || {},
        profileEvaluation: route.profile_evaluation || null,
        visitedShelters: route.visited_shelters || [],
        warnings: Array.isArray(route.warnings)
          ? route.warnings
          : [],
        recommendationStatus:
          route.recommendation_status || "recommended",
        message: route.message || "",
      };
    }

    try {
      const routeCriterion = options?.criterionOverride || criterion;

      const data = await fetchRoute({
        start: selectedStartId,
        end: selectedEndId,
        waypoints: selectedWaypoints,
        criterion: routeCriterion,
        algorithm: options.algorithm,
        personalizationEnabled: user ? personalizationEnabled : undefined,
      });

      const routes = Array.isArray(data.routes)
        ? data.routes
            .map(normalizeAlgorithmRoute)
            .filter((route) => route.positions.length > 1)
        : [normalizeAlgorithmRoute(data)].filter(
            (route) => route.positions.length > 1,
          );

      if (routes.length === 0) {
        throw new Error("Backend nie zwrócił poprawnej geometrii trasy.");
      }

      const primaryRoute =
        routes.find((route) => route.algorithm === "dijkstra") || routes[0];

      setRouteResult({
        ...primaryRoute,
        startPointId: data.start_point?.id || selectedStartId,
        endPointId: data.end_point?.id || selectedEndId,
        waypoints: data.waypoints || [],
        routes,
        pathIds: primaryRoute.pathIds,
        routeNodes: primaryRoute.routeNodes,
        positions: primaryRoute.positions,
        distance: primaryRoute.distance,
        time: primaryRoute.time,
        elevation: primaryRoute.elevation,
        difficulty: primaryRoute.difficulty,
        routeWeight: primaryRoute.routeWeight,
        criterion: routeCriterion,
      });
    } catch (error) {
      if (options.algorithm) throw error;
      console.error("Błąd wyznaczania trasy:", error);
      alert(error.message || "Nie udało się wyznaczyć trasy.");
      setRouteResult(null);
    } finally {
      setLoadingRoutes(false);
    }
  }

  async function handleRegister() {
    if (!registerName || !registerEmail || !registerPassword) {
      setAuthMessage("Uzupełnij wszystkie pola rejestracji.");
      return;
    }

    try {
      const data = await registerUser({
        name: registerName,
        email: registerEmail,
        password: registerPassword,
      });

      setAuthMessage(data.message || "Konto zostało utworzone. Możesz się zalogować.");
      setAuthMode("login");
      setRegisterName("");
      setRegisterEmail("");
      setRegisterPassword("");
    } catch (error) {
      console.error("Błąd rejestracji:", error);
      setAuthMessage(error.message || "Błąd połączenia z backendem.");
    }
  }

  async function handleLogin() {
    if (!loginEmail || !loginPassword) {
      setAuthMessage("Wpisz email i hasło.");
      return;
    }

    try {
      const data = await loginUser({ email: loginEmail, password: loginPassword });
      criterionChosen.current = false;
      setCriterion(DEFAULT_ROUTE_CRITERION);
      setPreferenceReadyFor(null);
      setUser(data.user);
      setAuthMessage("");
      setShowAuthModal(false);
      setLoginEmail("");
      setLoginPassword("");
    } catch (error) {
      console.error("Błąd logowania:", error);
      setAuthMessage(error.message || "Nieprawidłowy email lub hasło.");
    }
  }

  async function handleLogout() {
    try {
      await logoutUser();
    } catch (error) {
      alert(error.message || "Nie udało się wylogować. Spróbuj ponownie.");
      return;
    }
    setFavoriteRoutes([]);
    setFavoritePreview(null);
    setRouteResult(null);
    setUser(null);
    criterionChosen.current = false;
    setCriterion(DEFAULT_ROUTE_CRITERION);
    setPreferenceReadyFor(null);
    setShowUserPanel(false);
    setProfile({
      age_years: "",
      experience_level: DEFAULT_EXPERIENCE_LEVEL,
      route_preference: "",
      prefer_shelters: false,
      custom_limits: {},
    });
    setProfileMessage("");
  }

  async function addRouteToFavorites(variant) {
    if (!user) {
      openLoginModal("Zaloguj się, aby dodać trasę do ulubionych.");
      return;
    }

    if (!routeResult) {
      alert("Najpierw wyznacz trasę.");
      return;
    }

    const startNode = variant.routeNodes[0];
    const endNode = variant.routeNodes.at(-1);
    const favoriteData = {
      route_name: [startNode.name, ...routeResult.waypoints.map(getPointName), endNode.name]
        .join(" → ").slice(0, 255),
      start_point_name: startNode.name,
      end_point_name: endNode.name,
      distance_km: variant.distance,
      time_min: variant.time,
      elevation_gain_m: variant.elevation,
      criterion: routeResult.criterion,
      path: {
        start_id: routeResult.startPointId,
        end_id: routeResult.endPointId,
        waypoints: routeResult.waypoints.map((point) => point.id),
        node_ids: variant.pathIds,
        algorithm: variant.algorithm,
      },
    };

    try {
      const data = await saveFavoriteRoute(favoriteData);
      alert("Trasa została dodana do ulubionych i zapisana w bazie.");
      setFavoriteRoutes((prevFavorites) => [
        {
          id: data.favorite_id,
          userId: user.id,
          name: favoriteData.route_name,
          distance: favoriteData.distance_km,
          time: data.path?.time_min ?? favoriteData.time_min,
          elevation: favoriteData.elevation_gain_m,
          criterion: favoriteData.criterion,
          path: data.path || favoriteData.path,
          startPointName: favoriteData.start_point_name,
          endPointName: favoriteData.end_point_name,
        },
        ...prevFavorites,
      ]);
    } catch (error) {
      console.error("Błąd zapisu ulubionej trasy:", error);
      alert(error.message || "Nie udało się dodać trasy do ulubionych.");
    }
  }


  async function removeFavoriteRoute(favoriteId) {
    await deleteFavoriteRoute(favoriteId);
    setFavoriteRoutes((routes) => routes.filter((route) => route.id !== favoriteId));
    setFavoritePreview((preview) => preview?.id === favoriteId ? null : preview);
  }

  function showFavoriteRoute(route) {
    setFavoritePreview({
      id: route.id,
      algorithm: route.path.algorithm,
      positions: route.path.positions,
    });
    scrollToPlanner();
  }

  async function calculateFavoriteRoute(route) {
    const savedPath = route.path;
    const [oldStartName, oldEndName] = route.name.split(" → ");
    const starts = allSearchPoints.filter((point) => savedPath?.start_id
      ? point.id === savedPath.start_id
      : point.name === (route.startPointName || oldStartName));
    const ends = allSearchPoints.filter((point) => savedPath?.end_id
      ? point.id === savedPath.end_id
      : point.name === (route.endPointName || oldEndName));
    if (starts.length !== 1 || ends.length !== 1) {
      throw new Error("Nie można jednoznacznie odnaleźć punktów tej trasy. Wybierz je ponownie w planerze.");
    }
    const start = starts[0];
    const end = ends[0];
    const savedWaypoints = (savedPath?.waypoints || []).map((id) =>
      allSearchPoints.find((point) => point.id === id),
    );
    if (savedWaypoints.some((point) => !point)) {
      throw new Error("Nie można odnaleźć punktu pośredniego zapisanej trasy.");
    }
    const savedCriterion = route.criterion || "time";
    selectStartPoint(start);
    selectEndPoint(end);
    setWaypoints(savedWaypoints.map(makeWaypoint));
    selectCriterion(savedCriterion);
    await calculateRoute({
      startOverride: start.id,
      endOverride: end.id,
      waypointsOverride: savedWaypoints.map((point) => point.id),
      criterionOverride: savedCriterion,
      algorithm: savedPath?.algorithm || "dijkstra",
    });
    setActiveTab("plan");
    scrollToPlanner();
  }

  async function loadUserProfile() {
    if (!user) return;

    try {
      const data = await getUserProfile();

      setProfile({
        age_years: data.age_years || "",
        experience_level: data.experience_level || DEFAULT_EXPERIENCE_LEVEL,
        route_preference: normalizeRoutePreference(data.route_preference),
        prefer_shelters: Boolean(data.prefer_shelters),
        custom_limits: data.custom_limits || {},
      });
    } catch (error) {
      console.error("Błąd pobierania profilu:", error);
      setProfileMessage("Nie udało się pobrać profilu.");
    }
  }

  async function handleSaveProfile(event) {
    event.preventDefault();

    if (!user) return;

    try {
      const data = await updateUserProfile({
        age_years: profile.age_years === "" ? null : Number(profile.age_years),
        experience_level: profile.experience_level,
        route_preference: profile.route_preference,
        prefer_shelters: profile.prefer_shelters,
        custom_limits: Object.fromEntries(
          Object.entries(profile.custom_limits)
            .filter(([, value]) => value !== "")
            .map(([key, value]) => [key, Number(value)]),
        ),
      });

      selectCriterion(profile.route_preference || DEFAULT_ROUTE_CRITERION);
      setRouteResult(null);
      alert(data.message || "Profil zaktualizowany!");
      setShowUserPanel(false);
      setProfileMessage("");
    } catch (error) {
      console.error("Błąd zapisu profilu:", error);
      alert(error.message || "Błąd aktualizacji profilu");
      setProfileMessage(error.message || "Nie udało się zapisać profilu.");
    }
  }

  function openUserPanel() {
    setShowUserPanel(true);
    setProfileMessage("");
    loadUserProfile();
  }

  return (
    <>
      <Header
        user={user}
        onLoginClick={() => openLoginModal()}
        onLogout={handleLogout}
        onPlanClick={scrollToPlanner}
        onUserPanelClick={openUserPanel}
      />

      {showScrollTop && (
        <button
          className="scroll-top-button"
          onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
        >
          ↑
        </button>
      )}

      {showAuthModal && (
        <AuthModal
          authMode={authMode}
          authMessage={authMessage}
          loginEmail={loginEmail}
          loginPassword={loginPassword}
          registerName={registerName}
          registerEmail={registerEmail}
          registerPassword={registerPassword}
          onClose={closeAuthModal}
          onModeChange={handleModeChange}
          onLoginEmailChange={setLoginEmail}
          onLoginPasswordChange={setLoginPassword}
          onRegisterNameChange={setRegisterName}
          onRegisterEmailChange={setRegisterEmail}
          onRegisterPasswordChange={setRegisterPassword}
          onLogin={handleLogin}
          onRegister={handleRegister}
        />
      )}

      {showUserPanel && user && (
        <div className="modal-backdrop profile-backdrop">
          <div
            className="profile-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="profile-title"
          >
            <button
              type="button"
              className="modal-close"
              aria-label="Zamknij profil"
              onClick={() => {
                setShowUserPanel(false);
                setProfileMessage("");
              }}
            >
              ×
            </button>

            <h2 id="profile-title">Twój profil</h2>

            <form className="profile-form" onSubmit={handleSaveProfile}>
              <label>
                Wiek (lata)
                <input
                  type="number"
                  min="1"
                  max="120"
                  value={profile.age_years}
                  onChange={(event) =>
                    setProfile({
                      ...profile,
                      age_years: event.target.value,
                    })
                  }
                />
              </label>

              <label>
                Poziom doświadczenia
                <select
                  value={profile.experience_level}
                  aria-describedby="experience-description"
                  onChange={(event) =>
                    setProfile({
                      ...profile,
                      experience_level: event.target.value,
                    })
                  }
                >
                  {Object.entries(EXPERIENCE_LEVELS).map(([level, { label }]) => (
                    <option key={level} value={level}>{label}</option>
                  ))}
                </select>
                <small id="experience-description">
                  {EXPERIENCE_LEVELS[profile.experience_level]?.description}
                </small>
              </label>

              <label>
                Preferowana trasa
                <select
                  value={profile.route_preference}
                  onChange={(event) =>
                    setProfile({
                      ...profile,
                      route_preference: event.target.value,
                    })
                  }
                >
                  <option value="">Wybierz trasę</option>
                  {Object.entries(ROUTE_CRITERION_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>{label}</option>
                  ))}
                </select>
              </label>

              <details
                className="profile-limits"
                onInvalid={(event) => { event.currentTarget.open = true; }}
              >
                <summary>Własne limity trasy</summary>
                <p><small>Aby przywrócić ustawienie domyślne, wyczyść pole i zapisz profil.</small></p>
                <div className="profile-limit-fields">
                  {CUSTOM_LIMIT_FIELDS.map(({ key, label, min, max, step = "1" }) => (
                    <label key={key}>
                      {label}
                      <input
                        type="number"
                        min={min}
                        max={max}
                        step={step}
                        placeholder="Brak własnego limitu"
                        value={profile.custom_limits[key] ?? ""}
                        onChange={(event) => {
                          const value = event.target.value;
                          setProfile((current) => ({
                            ...current,
                            custom_limits: { ...current.custom_limits, [key]: value },
                          }));
                        }}
                      />
                    </label>
                  ))}
                </div>
              </details>

              <label className="profile-checkbox">
                <span>Trasa przez schronisko</span>
                <input
                  type="checkbox"
                  role="switch"
                  checked={profile.prefer_shelters}
                  onChange={(event) =>
                    setProfile({
                      ...profile,
                      prefer_shelters: event.target.checked,
                    })
                  }
                />
              </label>

              <button type="submit" className="profile-submit">
                Zapisz profil
              </button>
            </form>

            {profileMessage && (
              <p className="profile-error" role="alert">{profileMessage}</p>
            )}
          </div>
        </div>
      )}

      <main ref={plannerRef} className="main-layout">
        <div className="map-column">
          <div className="map-wrapper">
            <RouteMap
              nodes={searchPoints}
              edges={edges}
              nodeById={nodeById}
              routeResult={activeTab === "favorites" && favoritePreview ? favoritePreview : routeResult}
              onSetStart={selectStartPoint}
              onSetEnd={selectEndPoint}
              onAppendRoutePoint={!endId || waypoints.length < MAX_WAYPOINTS ? appendRoutePoint : undefined}
            />
          </div>

        </div>

        <section className="side-panel">
          <Tabs activeTab={activeTab} onTabChange={setActiveTab} />

          {activeTab === "plan" && (
            <PlannerPanel
              loadingGraph={loadingGraph}
              loadingRoutes={loadingRoutes || loadingRoutePreference}
              startSearch={startSearch}
              endSearch={endSearch}
              activeSearch={activeSearch}
              filteredStartNodes={filteredStartNodes}
              filteredEndNodes={filteredEndNodes}
              waypoints={waypoints}
              waypointSuggestions={filterPoints(
                allSearchPoints, waypoints.find((point) => point.key === activeSearch)?.search ?? "",
              )}
              canAppendRoutePoint={Boolean(endId) && waypoints.length < MAX_WAYPOINTS}
              onAppendRoutePoint={() => appendRoutePoint()}
              onWaypointFocus={setActiveSearch}
              onWaypointChange={updateWaypoint}
              onRemoveRoutePoint={removeRoutePoint}
              criterion={criterion}
              routeResult={routeResult}
              onStartFocus={() => {
                setActiveSearch("start");
              }}
              onEndFocus={() => {
                setActiveSearch("end");
              }}
              onBlurSearch={() => setActiveSearch(null)}
              onStartSearchChange={(value) => {
                setStartSearch(value);
                setStartId("");
                setActiveSearch("start");
              }}
              onEndSearchChange={(value) => {
                setEndSearch(value);
                setEndId("");
                setActiveSearch("end");
              }}
              onStartSelect={selectStartPoint}
              onEndSelect={selectEndPoint}
              onCriterionChange={selectCriterion}
              canPersonalize={Boolean(user)}
              personalizationEnabled={personalizationEnabled}
              onPersonalizationChange={setPersonalizationEnabled}
              onCalculateRoute={() => calculateRoute()}
              onAddFavorite={addRouteToFavorites}
            />
          )}

          {activeTab === "favorites" && (
            <FavoriteRoutes
              user={user}
              favoriteRoutes={favoriteRoutes}
              onDelete={removeFavoriteRoute}
              onShow={showFavoriteRoute}
              onCalculate={calculateFavoriteRoute}
              loading={loadingRoutes || loadingGraph || loadingRoutePreference}
            />
          )}
        </section>
      </main>
    </>
  );
}

export default App;
