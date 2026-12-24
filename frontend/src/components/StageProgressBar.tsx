import {
  INTERVIEW_STAGES,
  InterviewStageKey,
  stageIndexOf,
} from "../lib/interviewApi";

interface StageProgressBarProps {
  stage: InterviewStageKey;
  topic: string;
  questionIndex: number;
  totalQuestions: number;
}

export function StageProgressBar({
  stage,
  topic,
  questionIndex,
  totalQuestions,
}: StageProgressBarProps) {
  const activeIdx = stageIndexOf(stage);

  return (
    <section className="card stage-bar" aria-label="Interview stage progress">
      <div className="stage-steps">
        {INTERVIEW_STAGES.map((item, idx) => {
          const stateClass =
            idx === activeIdx ? "active" : idx < activeIdx ? "done" : "";
          return (
            <span key={item.key} className={`stage-pill ${stateClass}`}>
              {item.label.replace(/^\d+\.\s*/, "")}
            </span>
          );
        })}
      </div>
      <div className="stage-topic">
        Topic: <strong>{topic}</strong>
        {totalQuestions > 0 && stage !== "intro" && stage !== "wrap_up"
          ? ` (Q${Math.min(questionIndex + 1, totalQuestions)}/${totalQuestions})`
          : ""}
      </div>
    </section>
  );
}
