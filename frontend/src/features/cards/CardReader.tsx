import { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Bookmark,
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  FilePenLine,
  MessageCircle,
  BookOpen,
} from "lucide-react";
import { CardMarkdown } from "./CardMarkdown";
import { Dialog } from "../../shared/Dialog";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import { ReaderChat } from "../reader/ReaderAssist";
import { swipeStep } from "../discover/quickReadNavigation";
import { getCard, type Card } from "./api";
import "../reader/reader.css";

export function PaperCover({ card }: { card: Card }) {
  const [failed, setFailed] = useState(false);
  const ink =
    Array.from(card.title_en || card.title_zh).reduce(
      (a, c) => a + c.charCodeAt(0),
      0,
    ) % 4;
  if (card.images[0] && !failed)
    return (
      <img
        loading="lazy"
        onError={() => setFailed(true)}
        className="pl-cover"
        src={card.images[0]}
        alt={card.title_zh || card.title_en}
      />
    );
  return (
    <span className={"pl-typecover pl-ink-" + ink}>
      <svg viewBox="0 0 120 28" aria-hidden="true" width="120" height="28">
        {[0, 1, 2, 3].map((i) => (
          <path
            key={i}
            d={`M0 ${6 + i * 5} H${26 + i * 9} l10 -5 h52`}
            stroke="currentColor"
            strokeWidth="1.3"
            fill="none"
          />
        ))}
      </svg>
      <strong>{card.title_zh || card.title_en}</strong>
      <svg
        className="pl-printed"
        viewBox="0 0 110 32"
        aria-hidden="true"
        width="110"
        height="32"
      >
        {Array.from({ length: 40 }, (_, i) => (
          <circle
            key={i}
            cx={5 + (i % 10) * 11}
            cy={4 + Math.floor(i / 10) * 8}
            r={(i + ink) % 7 < 2 ? 2.5 : 1}
            fill="currentColor"
          />
        ))}
      </svg>
    </span>
  );
}

function Gallery({ card }: { card: Card }) {
  const { tr } = usePreferences();
  const [figure, setFigure] = useState(0);
  if (!card.images.length)
    return (
      <div className="pl-gallery pl-text-gallery">
        <PaperCover card={card} />
      </div>
    );
  return (
    <div className="pl-gallery">
      <img
        src={card.images[figure]}
        alt={tr("论文配图", "Paper figure") + " " + (figure + 1)}
      />
      {card.images.length > 1 && (
        <div className="pl-slide">
          <button
            className="icon-button"
            aria-label={tr("上一张图", "Previous figure")}
            onClick={() =>
              setFigure((figure + card.images.length - 1) % card.images.length)
            }
          >
            <ChevronLeft size={18} />
          </button>
          <span aria-live="polite">
            {figure + 1} / {card.images.length}
          </span>
          <button
            className="icon-button"
            aria-label={tr("下一张图", "Next figure")}
            onClick={() => setFigure((figure + 1) % card.images.length)}
          >
            <ChevronRight size={18} />
          </button>
        </div>
      )}
    </div>
  );
}

type Props = {
  card: Card;
  onClose: () => void;
  onEdit: () => void;
  onBookmark: () => Promise<boolean | null>;
  configure: () => void;
  previous?: () => void;
  next?: () => void;
};

export function CardReader({
  card,
  onClose,
  onEdit,
  onBookmark,
  configure,
  previous,
  next,
}: Props) {
  const { user, openLogin } = useAuth();
  const { tr } = usePreferences();
  const [chat, setChat] = useState(false);
  const [started, setStarted] = useState(false);
  const [prompt, setPrompt] = useState<{ text: string; revision: number }>();
  const [saved, setSaved] = useState(card.saved);
  useEffect(() => setSaved(card.saved), [card.saved]);
  const touch = useRef<{
    x: number;
    y: number;
    time: number;
    top: boolean;
    bottom: boolean;
  } | null>(null);
  const sections = [
    [tr("为什么研究这个问题", "Motivation"), card.motivation],
    [tr("作者如何解决", "Method"), card.method],
    [tr("实验结果怎么样", "Experiments and results"), card.results],
  ];
  const questions = [
    tr("核心机制与基线有何区别？", "How does this differ from the baseline?"),
    tr("单卡 A100 怎么复现？", "How can I reproduce it on one A100?"),
    tr("哪些消融支持结论？", "Which ablations support the claims?"),
    tr("局限与改进方向？", "Limitations and possible improvements?"),
  ];
  return (
    <Dialog
      label={card.title_zh || card.title_en}
      className="pl-reader"
      onClose={onClose}
    >
      <header className="pl-reader-top">
        <span>
          {[card.venue, card.year].filter(Boolean).join(" · ") ||
            card.title_zh ||
            card.title_en}
        </span>
        {card.can_edit && (
          <button
            className="icon-button"
            aria-label={tr("编辑卡片", "Edit card")}
            onClick={onEdit}
          >
            <FilePenLine size={18} />
          </button>
        )}
        {(previous || next) && (
          <>
            <button
              className="icon-button"
              aria-label={tr("上一篇", "Previous paper")}
              disabled={!previous}
              onClick={previous}
            >
              <ArrowUp size={18} />
            </button>
            <button
              className="icon-button"
              aria-label={tr("下一篇", "Next paper")}
              disabled={!next}
              onClick={next}
            >
              <ArrowDown size={18} />
            </button>
          </>
        )}
      </header>
      <div
        className="pl-reader-body"
        data-chat={chat}
        onTouchStart={(e) => {
          touch.current = null;
          if (
            chat ||
            e.touches.length !== 1 ||
            (e.target as HTMLElement).closest("button,a,input,textarea")
          )
            return;
          const el = e.currentTarget;
          const t = e.touches[0];
          touch.current = {
            x: t.clientX,
            y: t.clientY,
            time: e.timeStamp,
            top: el.scrollTop <= 1,
            bottom: el.scrollTop + el.clientHeight >= el.scrollHeight - 2,
          };
        }}
        onTouchEnd={(e) => {
          const start = touch.current;
          touch.current = null;
          if (!start || e.touches.length || window.getSelection()?.toString())
            return;
          const end = e.changedTouches[0];
          const direction = swipeStep(
            end.clientX - start.x,
            end.clientY - start.y,
            e.timeStamp - start.time,
            start.top,
            start.bottom,
          );
          if (direction === 1) next?.();
          if (direction === -1) previous?.();
        }}
      >
        <Gallery card={card} />
        <article className="pl-story" hidden={chat}>
          <h2>{card.title_zh || card.title_en}</h2>
          {card.title_zh && card.title_en && <p lang="en">{card.title_en}</p>}
          {card.tags.length > 0 && (
            <div className="pl-tags">
              {card.tags.map((t) => (
                <span key={t}>#{t}</span>
              ))}
            </div>
          )}
          {card.markdown?.trim() ? (
            <CardMarkdown text={card.markdown} />
          ) : (
            sections.map(
              ([title, text], i) =>
                text && (
                  <section key={i}>
                    <h3>
                      <span>0{i + 1}</span>
                      {title}
                    </h3>
                    <CardMarkdown text={text} />
                  </section>
                ),
            )
          )}
        </article>
        {user && (
          <div className="pl-questions" hidden={!chat}>
            <div>
              {questions.map((text) => (
                <button
                  key={text}
                  onClick={() =>
                    setPrompt((old) => ({
                      text,
                      revision: (old?.revision ?? 0) + 1,
                    }))
                  }
                >
                  {text}
                </button>
              ))}
            </div>
            {started ? (
              <ReaderChat
                paperId={card.id}
                title={card.title_en || card.title_zh}
                signedIn
                openLogin={openLogin}
                configure={configure}
                prompt={prompt}
                visible={chat}
              />
            ) : null}
          </div>
        )}
      </div>
      <footer className="pl-actions">
        <button
          aria-pressed={saved}
          onClick={async () => {
            const value = await onBookmark();
            if (value !== null) setSaved(value);
          }}
        >
          <Bookmark size={17} fill={saved ? "currentColor" : "none"} />
          {saved ? tr("已收藏", "Saved") : tr("收藏", "Save")}
        </button>
        <a
          href={
            "/api/v1/export?format=bibtex&ids=" +
            encodeURIComponent(card.paper_id)
          }
          download
          onClick={(e) => {
            if (!user) {
              e.preventDefault();
              openLogin();
            }
          }}
        >
          <Download size={17} />
          BibTeX
        </a>
        {card.url && (
          <a href={card.url} target="_blank" rel="noopener noreferrer">
            <ExternalLink size={17} />
            {tr("原文", "Source")}
          </a>
        )}
        <button
          aria-expanded={chat}
          onClick={() => {
            if (!user) return openLogin();
            setStarted(true);
            setChat(!chat);
          }}
        >
          {chat ? <BookOpen size={17} /> : <MessageCircle size={17} />}
          {chat ? tr("返回卡片", "Read") : tr("问 AI", "Ask AI")}
        </button>
      </footer>
    </Dialog>
  );
}

export function SavedCard({
  id,
  onClose,
  configure,
  toggleSaved,
  onEdit,
}: {
  id: string;
  onClose: () => void;
  configure: () => void;
  toggleSaved: (p: { id: string; saved: boolean }) => Promise<boolean | null>;
  onEdit: (card: Card) => void;
}) {
  const [card, setCard] = useState<Card>();
  const [failed, setFailed] = useState(false);
  const { tr } = usePreferences();
  useEffect(() => {
    const ctrl = new AbortController();
    getCard(id, ctrl.signal)
      .then(setCard)
      .catch(() => {
        if (!ctrl.signal.aborted) setFailed(true);
      });
    return () => ctrl.abort();
  }, [id]);
  if (!card || card.status !== "published")
    return (
      <Dialog
        label={tr("论文卡片", "Paper card")}
        onClose={onClose}
        className="pl-missing"
      >
        {failed || card
          ? tr("卡片已下架或暂时无法访问。", "Card unavailable.")
          : tr("正在读取…", "Loading…")}
      </Dialog>
    );
  return (
    <CardReader
      card={card}
      onClose={onClose}
      configure={configure}
      onEdit={() => onEdit(card)}
      onBookmark={async () => {
        const result = await toggleSaved({
          id: card.paper_id,
          saved: card.saved,
        });
        if (result !== null) setCard({ ...card, saved: result });
        return result;
      }}
    />
  );
}
