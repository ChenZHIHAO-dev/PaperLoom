/// <reference lib="es2022.intl" />
// Keep exact original sentences. Unmarked sentences remain available in the full text.
const cues = [
  ["result", /\b(?:outperforms?|achieves?|results (?:show|demonstrate)|experiments (?:show|demonstrate)|reduces? .{1,50} by \d)\b|实验表明|结果表明|实验结果|优于/iu],
  ["method", /\b(?:we (?:propose|present|introduce|develop|design)|this (?:paper|work) (?:presents|proposes|introduces))\b|本文提出|我们提出|我们设计/iu],
  ["problem", /\b(?:however|bottlenecks?|challenges?|limited by|suffer from|struggle to)\b|瓶颈|面临|然而|受限于/iu],
] as const;

export function abstractHighlights(text: string) {
  if (typeof Intl.Segmenter !== "function" || text.length < 300) return [];
  const hits: { label: string; sentence: string }[] = [];
  for (const { segment } of new Intl.Segmenter(undefined, { granularity: "sentence" }).segment(text)) {
    const sentence = segment.trim();
    if (sentence.length > 420 || !/[.!?。！？]["’”)]?$/u.test(sentence)) continue;
    const match = cues.find(([, re]) => re.test(sentence));
    if (match && !hits.some(({ label }) => label === match[0])) hits.push({ label: match[0], sentence });
    if (hits.length === cues.length) break;
  }
  return hits.length >= 2 && hits.map(h => h.sentence).join(" ").length < text.length * 0.85 ? hits : [];
}
