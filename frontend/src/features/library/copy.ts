import { ApiError } from "../../shared/api";

type Translate = (zh: string, en: string) => string;

export function libraryError(error: unknown, tr: Translate) {
  if (!(error instanceof ApiError)) {
    return tr("连接失败，请重试。", "Connection failed. Try again.");
  }

  switch (error.code) {
    case "invalid_folder_name":
      return tr("请输入有效名称，避免斜杠或控制字符。", "Enter a name without slashes or control characters.");
    case "folder_name_taken":
      return tr("同级已有这个名称，请换一个。", "This name is already used in the same folder.");
    case "folder_limit":
      return tr("最多可建 500 个文件夹，嵌套不超过 8 层。", "Up to 500 folders and 8 levels are supported.");
    case "folder_not_empty":
      return tr("请先移出论文并清空子文件夹。", "Move the papers out and remove subfolders first.");
    case "folder_not_found":
    case "library_item_not_found":
      return tr("目录或论文已变更，请刷新后重试。", "The folder or paper changed. Refresh and retry.");
    case "local_pdf_invalid":
      return tr("无法读取这份 PDF，请检查文件是否完整。", "This PDF could not be read. Check that the file is intact.");
    case "local_pdf_encrypted":
      return tr("请上传无密码保护的 PDF。", "Upload a PDF without password protection.");
    case "invalid_local_title":
      return tr("请输入 1–300 个字符的标题。", "Enter a title of 1–300 characters.");
    case "local_library_quota":
      return tr(
        "本地上传已达到账号上限（500 份或 256 MiB）。",
        "Your account has reached its upload limit (500 PDFs or 256 MiB).",
      );
    case "local_paper_not_found":
      return tr("这篇论文已不在当前库中。", "This paper is no longer in the current library.");
    case "invalid_local_upload":
      return tr("无法识别上传的文件，请重新选择。", "The uploaded file could not be recognized. Choose it again.");
  }
  if (error.status === 413) return tr("单份 PDF 不能超过 20 MiB。", "Each PDF must be 20 MiB or smaller.");
  if (error.status === 415) return tr("请选择 PDF 文件。", "Choose a PDF file.");
  if (error.status === 401) return tr("登录已过期，请重新登录。", "Your session has expired. Sign in again.");
  return tr("操作未完成，请重试。", "The action could not be completed. Try again.");
}

export function fileSize(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.ceil(bytes / 1024))} KiB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`;
}
