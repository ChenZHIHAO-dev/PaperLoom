import { ChatError } from "./api";
import type { ChatTurn, Translate } from "./types";

export const isActiveTurn = (turn: ChatTurn) => ["queued", "preparing", "running"].includes(turn.status);
export const characters = (value: string) => Array.from(value).length;

export function turnState(value: string, tr: Translate) {
  const states: Record<string, [string, string]> = {
    queued: ["等待执行", "Queued"], preparing: ["准备论文材料", "Preparing paper material"], running: ["正在回答", "Answering"],
    completed: ["已完成", "Completed"], failed: ["回答失败", "Failed"], cancelled: ["已取消待执行请求", "Pending request cancelled"], interrupted: ["执行中断", "Interrupted"],
  };
  return states[value] ? tr(...states[value]) : tr("状态待确认", "Status unavailable");
}

export function chatFailure(value: unknown, tr: Translate) {
  const code = typeof value === "string" ? value : value instanceof ChatError ? value.code : "request_failed";
  const reasons: Record<string, [string, string]> = {
    vision_too_many_images: ["每次最多添加4张图片。", "Add at most 4 images per turn."],
    vision_image_too_large: ["每张图片不得超过8MB，已保留当前问题。", "Each image must be no larger than 8 MB; your question is retained."],
    vision_image_invalid: ["请选择有效的 PNG、JPEG 或 WebP 图片。", "Choose a valid PNG, JPEG or WebP image."],
    vision_upload_failed: ["图片上传未完成，请重试或移除该图片。", "The upload did not complete. Retry it or remove the image."],
    document_too_many: ["每次最多添加4份文档。", "Add at most 4 documents per turn."],
    document_too_large: ["每份文档不得超过10MB，已保留当前问题。", "Each document must be no larger than 10 MB; your question is retained."],
    document_text_too_large: ["文档提取文本超过20万字符，请缩小文档后重新上传。", "The extracted document text exceeds 200,000 characters. Upload a smaller document."],
    unsupported_document_type: ["请选择 PDF、UTF-8 TXT、Markdown 或 DOCX 文档。", "Choose a PDF, UTF-8 TXT, Markdown or DOCX document."],
    invalid_document_upload: ["文档格式与内容不匹配，或文件无法读取，请更换有效文档。", "The document format and content do not match, or the file could not be read. Choose a valid document."],
    document_encrypted: ["无法读取加密文档，请上传未加密版本。", "Encrypted documents cannot be read. Upload an unencrypted version."],
    document_empty: ["文档中没有可提取的文字，请更换含有文本的文档。", "The document has no extractable text. Choose a document containing text."],
    document_unreadable: ["文档文字无法提取，请更换文档后重试。", "The document text could not be extracted. Try another document."],
    document_storage_limit: ["未使用文档存储已达上限，请移除未使用文档后重试。", "Unused-document storage is full. Remove unused documents before retrying."],
    document_not_found: ["没有找到这份文档，请重新上传。", "The document was not found. Upload it again."],
    document_in_use: ["文档已属于保存的对话，其历史记录会保留。", "The document belongs to a saved conversation; its history is retained."],
    invalid_document_selection: ["文档选择无效，请检查文档数量与上传状态。", "The document selection is invalid. Check its count and upload status."],
    document_unavailable: ["文档已不可用，请移除后重新上传。", "The document is unavailable. Remove it and upload again."],
    document_upload_failed: ["文档上传未完成，请重试或移除该文档。", "The document upload did not complete. Retry it or remove the document."],
    document_preview_failed: ["文档预览未能载入，请重新读取。", "The document preview could not load. Try loading it again."],
    chat_title_invalid: ["名称需为1至120个字符，不能包含换行或控制字符。", "Use a title of 1–120 characters without newlines or control characters."],
    image_too_large: ["每张图片不得超过8MB，已保留当前问题。", "Each image must be no larger than 8 MB; your question is retained."],
    image_pixels_exceeded: ["图片分辨率过大，请缩小后重新上传。", "The image resolution is too large. Resize it before uploading."],
    image_storage_limit: ["未使用图片存储已达上限，请移除未使用图片后重试。", "Unused-image storage is full. Remove unused images before retrying."],
    unsupported_image_type: ["请选择有效的 PNG、JPEG 或 WebP 图片。", "Choose a valid PNG, JPEG or WebP image."],
    animated_image_not_supported: ["暂不支持动态图片，请上传静态 PNG、JPEG 或 WebP。", "Animated images are not supported. Upload a static PNG, JPEG or WebP."],
    invalid_image_upload: ["图片无法读取，请更换有效图片后重试。", "The image could not be read. Try a valid image."],
    invalid_image_selection: ["图片选择无效，请检查图片数量与上传状态。", "The image selection is invalid. Check its count and upload status."],
    chat_images_too_large: ["视觉材料超过模型输入上限，请减少图片后显式发送新请求。", "Visual material exceeds the model input limit. Reduce the images and explicitly send a new request."],
    image_unavailable: ["图片已不可用，请移除后重新上传。", "The image is unavailable. Remove it and upload again."],
    image_not_found: ["没有找到这张图片，请重新上传。", "The image was not found. Upload it again."],
    renderer_unavailable: ["论文页图像暂时无法准备。", "Paper page images could not be prepared."],
    provider_image_not_supported: ["当前模型接口不接受图片。请更换支持图片的模型，或关闭自动图表并移除上传图片后显式发送新请求。", "This model API does not accept images. Choose an image-capable model, or disable automatic figures and remove uploads before explicitly sending a new request."],
    chat_title_conflict: ["名称已在别处修改，请重新载入后保存。", "The title changed elsewhere. Reload it before saving."],
    analysis_unconfigured: ["请先在“我的”中保存模型 API 配置。", "Save your model API settings in My first."],
    daily_budget_exhausted: ["今日额度已用尽，问题已保留。", "Today's allowance is exhausted; your question is retained."],
    chat_cancel_unavailable: ["请求已开始执行或已结束，无法取消。", "The request has started or ended and cannot be cancelled."],
    chat_context_too_large: ["会话或论文材料已达上限，请新建对话或更换论文。", "The conversation or paper material exceeds the limit. Start a new chat or choose another paper."],
    chat_question_invalid: ["问题为空或超过长度上限，请检查后发送。", "The question is empty or too long. Check it before sending."],
    chat_turn_limit: ["本会话已达轮数上限，请新建对话。", "This conversation reached its turn limit. Start a new chat."],
    chat_not_found: ["没有找到这段对话或论文。", "The conversation or paper was not found."],
    chat_request_conflict: ["请求标识与内容不一致，请编辑问题后重新发送。", "The request ID does not match this content. Edit the question before sending again."],
    not_configured: ["请先在“我的”中保存模型 API 配置。", "Save your model API settings in My first."],
    chat_not_configured: ["请先在“我的”中保存模型 API 配置。", "Save your model API settings in My first."],
    configuration_changed: ["模型配置已变化，请刷新后重新发送。", "Model settings changed. Refresh before sending again."],
    stale_configuration: ["模型配置已变化，请刷新后重新发送。", "Model settings changed. Refresh before sending again."],
    conversation_busy: ["本会话已有执行中的请求。", "This conversation already has an active request."],
    chat_busy: ["本会话已有执行中的请求。", "This conversation already has an active request."],
    turn_not_cancellable: ["请求已开始执行或已结束，无法取消。", "The request has started or ended and cannot be cancelled."],
    job_not_cancellable: ["请求已开始执行或已结束，无法取消。", "The request has started or ended and cannot be cancelled."],
    analysis_budget_exhausted: ["今日额度已用尽，问题已保留。", "Today's allowance is exhausted; your question is retained."],
    chat_budget_exhausted: ["今日额度已用尽，问题已保留。", "Today's allowance is exhausted; your question is retained."],
    question_too_long: ["问题超过长度上限，请缩短后再发送。", "The question is too long. Shorten it before sending."],
    history_too_large: ["会话材料已达上限，请新建对话。", "This conversation reached its material limit. Start a new chat."],
    too_many_turns: ["本会话已达轮数上限，请新建对话。", "This conversation reached its turn limit. Start a new chat."],
    material_unavailable: ["未能取得这篇论文的正文或完整摘要。", "This paper's body text or complete abstract could not be obtained."],
    provider_auth: ["模型服务身份验证失败，请检查个人 API 配置。", "Model authentication failed. Check your API settings."],
    provider_timeout: ["已达到模型等待时限，未自动重试。", "The model wait expired. No automatic retry was made."],
    provider_connection: ["模型连接中断，未自动重新发送。", "The model connection was interrupted. The request was not automatically resent."],
    provider_rate_limited: ["模型服务限制了请求频率，请稍后再提问。", "The model provider rate-limited the request. Try a new question later."],
    provider_unavailable: ["模型服务暂不可用。", "The model service is temporarily unavailable."],
    incomplete_model_output: ["回答中途停止，下面仅保留已收到的文本。", "The answer stopped early; only received text is retained below."],
    invalid_model_response: ["模型返回内容无法读取。", "The model response could not be read."],
    interrupted: ["执行已中断，没有自动重发请求。", "The request was interrupted and was not automatically resent."],
  };
  if (reasons[code]) return tr(...reasons[code]);
  if (value instanceof ChatError) {
    if (value.status === 413) return tr("附件或对话材料超过上限，已保留问题和附件。", "The attachments or conversation material exceed the limit; your question and attachments are retained.");
    if (value.status === 415) return tr("附件格式无法读取，请更换有效文件。", "The attachment format could not be read. Choose a valid file.");
    if (value.status === 401) return tr("登录状态已失效，请重新登录。", "Your session expired. Sign in again.");
    if (value.status === 403) return tr("当前账户没有此操作权限。", "This account cannot perform this action.");
    if (value.status === 404) return tr("没有找到这段对话或论文。", "The conversation or paper was not found.");
    if (value.status === 409) return tr("会话或配置已变化，请刷新后重试。", "The conversation or settings changed. Refresh and try again.");
    if (value.status === 429) return tr("当前额度或请求频率受限。", "The allowance or request rate is limited.");
    if (value.status === 400 || value.status === 422) return tr("请求未通过校验，请检查问题和配置。", "The request is not valid. Check your question and settings.");
  }
  return tr("请求未能完成，请重试或刷新已保存内容。", "The request could not finish. Retry or refresh saved content.");
}

export function safeChatError(value: unknown) {
  return value instanceof ChatError ? new ChatError(value.status, value.code) : new Error("request_failed");
}
