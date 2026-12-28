// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RoomStage } from "../RoomStage";

afterEach(cleanup);

const noop = () => undefined;
const room = (partialCaption: string, onDone: () => void) => (
  <RoomStage
    connState="connected" roleTitle={null} stage="intro" topic={null} questionIndex={0}
    totalQuestions={0} aiState="listening" stillListening={false} micLevel={0} muted={false}
    aiCaption="" turns={[]} partialCaption={partialCaption} startedAt={null} hasPlan={false} micError={null}
    devText="" onDevText={noop} onSend={noop} onStart={noop} onEnd={noop} onToggleMute={noop} onDone={onDone}
  />
);

const button = () => screen.queryByRole("button", { name: /i'm done/i });

it("offers 'I'm done' only while there is an answer to finish", () => {
  const onDone = vi.fn();
  const { rerender } = render(room("", onDone));
  expect(button()).toBeNull();
  rerender(room("I used Redis", onDone));
  fireEvent.click(button()!);
  expect(onDone).toHaveBeenCalledTimes(1);
});

it("takes Enter for it, except while typing or on another button", () => {
  const onDone = vi.fn();
  const { rerender } = render(room("", onDone));
  fireEvent.keyDown(document.body, { key: "Enter" });
  expect(onDone).not.toHaveBeenCalled();
  rerender(room("I used Redis", onDone));
  fireEvent.keyDown(screen.getByLabelText("Type an answer instead of speaking"), { key: "Enter" });
  fireEvent.keyDown(screen.getByRole("button", { name: "End call" }), { key: "Enter" });
  expect(onDone).not.toHaveBeenCalled();
  fireEvent.keyDown(document.body, { key: "Enter" });
  expect(onDone).toHaveBeenCalledTimes(1);
});
