import type { Topic } from "./types";

// 旧版汇总选择迁移为八个稳定子方向，避免删除入口后丢失已有兴趣或采集范围。
export const embodiedTopicIds = [
  "embodied_vla",
  "embodied_manipulation",
  "embodied_navigation",
  "embodied_world_models",
  "embodied_policy_learning",
  "embodied_locomotion",
  "embodied_sim2real",
  "embodied_perception",
] as const;

export function expandTopicIds(value: unknown): string[] {
  const ids = Array.isArray(value)
    ? value.filter((id): id is string => typeof id === "string")
    : [];
  return [
    ...new Set(
      ids.flatMap((id) => (id === "embodied" ? [...embodiedTopicIds] : [id])),
    ),
  ];
}

export const visibleTopics = (topics: Topic[]) =>
  topics.filter((topic) => topic.id !== "embodied");
