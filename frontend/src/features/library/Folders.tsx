import { useCallback, useState, type FormEvent } from "react";
import { FolderOpen, FolderPlus, FolderInput, Pencil, Trash2 } from "lucide-react";
import { ConfirmDialog } from "../../shared/ConfirmDialog";
import { Dialog } from "../../shared/Dialog";
import { usePreferences } from "../settings/preferences";
import { useAuth } from "../auth/AuthProvider";
import { folderRequest, type Folder, type LibraryItem } from "./api";
import { libraryError } from "./copy";

type Edit = { action: "new" | "rename" | "delete" } | { action: "move"; item: LibraryItem; title: string };
type Entry = Folder & { path: string; depth: number };

export function folderPaths(nodes: Folder[]) {
  const children = new Map<string | null, Folder[]>();
  for (const node of nodes) {
    const branch = children.get(node.parent_id) ?? [];
    branch.push(node);
    children.set(node.parent_id, branch);
  }
  const entries: Entry[] = [];
  function visit(parent: string | null, prefix: string, depth: number) {
    for (const node of children.get(parent) ?? []) {
      const path = prefix + node.name;
      entries.push({ ...node, path, depth });
      visit(node.id, path + " / ", depth + 1);
    }
  }
  visit(null, "", 0);
  return entries;
}

export function FolderTools({ folders, selected, select, edit }: {
  folders: Entry[]; selected?: string; select: (id: string) => void; edit: (value: Edit) => void;
}) {
  const { tr } = usePreferences();
  const current = folders.find((folder) => folder.id === selected);
  const create = tr("新建文件夹", "New folder");
  const rename = tr("重命名文件夹", "Rename folder");
  const remove = tr("删除空文件夹", "Delete empty folder");
  return <div className="library-folder-tools">
    <label>
      <FolderOpen size={17} aria-hidden="true" />
      <select aria-label={tr("文件夹", "Folder")} value={selected || ""} onChange={(e) => select(e.target.value)}>
        <option value="">{tr("所有文件夹", "All folders")}</option>
        <option value="unfiled">{tr("未归档", "Unfiled")}</option>
        {folders.map((node) => <option key={node.id} value={node.id}>
          {node.id === selected ? node.path : (node.depth ? "　".repeat(node.depth - 1) + "└ " : "") + node.name}
        </option>)}
      </select>
    </label>
    <button className="icon-button" type="button" title={create} aria-label={create} onClick={() => edit({action:"new"})}>
      <FolderPlus aria-hidden="true" size={18} />
    </button>
    {current && <>
      <button className="icon-button" type="button" title={rename} aria-label={rename} onClick={() => edit({action:"rename"})}>
        <Pencil aria-hidden="true" size={16} />
      </button>
      <button className="icon-button" type="button" title={remove} aria-label={remove} onClick={() => edit({action:"delete"})}>
        <Trash2 aria-hidden="true" size={16} />
      </button>
    </>}
  </div>;
}

export function MoveButton({ item, title, edit }: { item: LibraryItem; title: string; edit: (value: Edit) => void }) {
  const { tr } = usePreferences();
  const label = tr("移至文件夹", "Move to folder");
  return <button type="button" className="icon-button" title={label} aria-label={label + " " + title}
    onClick={() => edit({ action: "move", item, title })}>
    <FolderInput size={18} aria-hidden="true" />
  </button>;
}

export function useFolderEditor() {
  const [editor, edit] = useState<Edit | null>(null);
  const close = useCallback(() => edit(null), []);
  return { editor, edit, close };
}

export function FolderEditor({ folders, selected, editor, close, done }: {
  folders: Entry[]; selected?: string; editor: Edit; close: () => void; done: (next?: string) => void;
}) {
  const { user } = useAuth();
  const { tr } = usePreferences();
  const current = folders.find((folder) => folder.id === selected);
  const [name, setName] = useState(editor.action === "rename" ? current?.name || "" : "");
  const [target, setTarget] = useState((editor.action === "move" ? editor.item.folder_id : current?.id) || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const label = {
    new: tr("新建文件夹", "New folder"), rename: tr("重命名文件夹", "Rename folder"),
    delete: tr("删除空文件夹", "Delete empty folder"), move: tr("移至文件夹", "Move to folder"),
  }[editor.action];
  const dismiss = useCallback(() => { if (!busy) close(); }, [busy, close]);
  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!user || busy) return;
    setBusy(true);
    setError("");
    try {
      if (editor.action === "move") {
        await folderRequest(Number(user.id), "PUT", "/assignment", {
          kind: editor.item.kind, paper_id: editor.item.id, folder_id: target || null,
        });
        done();
      } else if (editor.action === "new") {
        const folder = await folderRequest<Folder>(Number(user.id), "POST", "", { name, parent_id: target || null });
        done(folder.id);
      } else if (current) {
        if (editor.action === "rename") {
          await folderRequest(Number(user.id), "PATCH", "/" + current.id, { name });
          done();
        } else {
          await folderRequest(Number(user.id), "DELETE", "/" + current.id);
          done(current.parent_id || "");
        }
      } else {
        setError(tr("请重新选择文件夹。", "Select a folder again."));
      }
    } catch (err) {
      setError(libraryError(err, tr));
    } finally {
      setBusy(false);
    }
  }
  if (editor.action === "delete") return (
    <ConfirmDialog title={label} danger confirmLabel={busy ? tr("正在删除…", "Deleting…") : tr("确认删除","Delete folder")}
      description={<><p>{current?.path}</p><p>{tr("只能删除没有论文和子文件夹的空文件夹。", "The folder must contain no papers or subfolders.")}</p>
        {error && <p role="alert" className="library-error">{error}</p>}</>}
      onClose={dismiss} onConfirm={()=>void submit()}/>
  );
  return <Dialog onClose={dismiss} className="local-paper-dialog" label={label}>
    <header className="local-paper-header"><h2>{label}</h2></header>
    <form className="local-paper-form" onSubmit={submit}>
      {editor.action === "move" && <p className="folder-subject">{editor.title}</p>}
      {(editor.action === "move" || editor.action === "new") && <label>
        {editor.action === "move" ? tr("目标文件夹", "Destination") : tr("上级文件夹", "Parent folder")}
        <select value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="">{editor.action === "move" ? tr("未归档", "Unfiled") : tr("根目录", "Root")}</option>
          {folders.map((entry) => <option key={entry.id} value={entry.id}>{entry.path}</option>)}
        </select>
      </label>}
      {(editor.action === "new" || editor.action === "rename") && <label>
        {tr("文件夹名称", "Folder name")}
        <input type="text" maxLength={64} value={name} required onChange={(e) => setName(e.target.value)} />
      </label>}
      {error && <p role="alert" className="library-error">{error}</p>}
      <div className="local-paper-actions">
        <button type="button" className="button secondary" disabled={busy} onClick={close}>{tr("取消", "Cancel")}</button>
        <button type="submit" className="button primary" disabled={busy ||
          (editor.action === "move" && target === (editor.item.folder_id || ""))}>
          {tr("保存", "Save")}
        </button>
      </div>
    </form>
  </Dialog>;
}
