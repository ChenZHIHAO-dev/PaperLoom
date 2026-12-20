import { createContext, useContext } from "react";
import type { TimezoneChoice } from "./planningLocation";
export const PlanningTimezone = createContext<TimezoneChoice>("local");
export const usePlanningTimezone = () => useContext(PlanningTimezone);
