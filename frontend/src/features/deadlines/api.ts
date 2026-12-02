import { api } from "../../shared/api";
import type { Conference } from "../../shared/types";
export const loadConferences = () =>
  api<{ items: Conference[]; demo: boolean }>("/deadlines");
