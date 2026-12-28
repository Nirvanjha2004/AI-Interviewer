// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { RoomStage } from "../RoomStage";

afterEach(cleanup);

const noop = () => undefined;
const room = (stillListening: boolean) => (
  <RoomStage
    connState="connected" roleTitle={null} stage="intro" topic={null} questionIndex={0}
    totalQuestions={0} aiState="listening" stillListening={stillListening} micLevel={0} muted={false}
    aiCaption="" turns={[]} partialCaption="" startedAt={null} hasPlan={false} micError={null}
    devText="" onDevText={noop} onSend={noop} onStart={noop} onEnd={noop} onToggleMute={noop} onDone={noop}
  />
);

it("says it is still listening only while the transcript is late", () => {
  const { rerender } = render(room(false));
  expect(screen.queryByText(/still listening/i)).toBeNull();
  rerender(room(true));
  expect(screen.getByRole("status").textContent).toMatch(/still listening/i);
  rerender(room(false));
  expect(screen.queryByText(/still listening/i)).toBeNull();
});
