import { ArrowUpRight, ListTree } from "lucide-react";
import { usePreferences } from "../settings/preferences";

export function ReadingGuide({ onAsk }: { onAsk: (text: string) => void }) {
  const { tr } = usePreferences();
  const prompts = [
    [tr("任务与瓶颈", "Problem"), tr("研究任务的输入、输出是什么？此前方法在哪种条件下失效，有什么证据？", "What are the task inputs and outputs? Where do prior methods fail and what evidence shows this?")],
    [tr("核心思路", "Key insight"), tr("作者抓住了什么规律？区分关键观察和据此提出的具体技术。", "What did the authors observe? Distinguish the central insight from the techniques it motivates.")],
    [tr("方法拆解", "Method"), tr("按数据流解释每一步的输入、处理和输出。各模块解决哪个瓶颈，代价是什么？", "Trace inputs, operations and outputs through the method. What bottleneck does each module address, at what cost?")],
    [tr("实验与消融", "Experiments"), tr("对照基线、实验条件和指标，哪些消融支持各模块的作用？哪些提升无法单独归因？", "Compare baselines, settings and metrics. Which ablations support each module, and which gains cannot be attributed individually?")],
    [tr("局限与复现", "Limitations"), tr("区分论文报告的局限与推测。若复现关键结论，最低限度需要做什么对照？", "Separate stated limitations from inference. What minimal controlled comparison would test the main claim?")],
  ];
  return <details className="reading-guide" open>
    <summary><ListTree size={18} aria-hidden="true" />{tr("精读提纲", "Reading guide")}</summary>
    <p>{tr("选择问题填入对话，编辑后再发送。", "Choose a question to edit in chat before sending.")}</p>
    {prompts.map(([name, question]) => <button type="button" key={name} title={question} onClick={() => onAsk(
      question + tr(" 请标出原文依据，材料缺失处注明未知。", " Cite supporting passages and flag missing information.")
    )}>{name}<ArrowUpRight size={15} aria-hidden="true" /></button>)}
  </details>;
}
