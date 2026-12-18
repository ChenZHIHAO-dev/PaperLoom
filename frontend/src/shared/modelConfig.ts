export type ModelConfigField = "api_base_url" | "model" | "api_key";
type Translate = (zh: string, en: string) => string;

export function missingModelFields(config: {
  api_base_url: string;
  model: string;
  has_api_key: boolean;
}): ModelConfigField[] {
  const missing: ModelConfigField[] = [];
  if (!config.api_base_url.trim()) missing.push("api_base_url");
  if (!config.model.trim()) missing.push("model");
  if (!config.has_api_key) missing.push("api_key");
  return missing;
}

export function modelConfigMessage(fields: ModelConfigField[] | undefined, tr: Translate) {
  const names: Record<ModelConfigField, string> = {
    api_base_url: "API Base URL",
    model: tr("模型名称", "Model name"),
    api_key: "API Key",
  };
  const missing = (fields ?? []).map((field) => names[field]).filter(Boolean);
  if (!missing.length) {
    return tr("请检查并保存完整的模型 API 配置。", "Check and save a complete model API configuration.");
  }
  return tr(
    `请补充 ${missing.join("、")} 后保存配置。`,
    `Fill in ${missing.join(", ")} and save your settings.`,
  );
}
