// pobieranie punktów wyświetlanych na mapie
import { useEffect, useState } from "react";
import { fetchPoints } from "../api/hikeupApi";

export function useMapData() {
  const [searchPoints, setSearchPoints] = useState([]);
  const [loadingGraph, setLoadingGraph] = useState(true);

  useEffect(() => {
    async function loadMapData() {
      try {
        setLoadingGraph(true);
        setSearchPoints(await fetchPoints());
      } catch (error) {
        console.error("Błąd pobierania danych mapy:", error);
      } finally {
        setLoadingGraph(false);
      }
    }

    loadMapData();
  }, []);

  return { searchPoints, loadingGraph };
}
