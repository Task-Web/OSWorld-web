import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import Avatar from "./Avatar";

test("renders initials for an absent or failed avatar and accepts a new valid image", () => {
  const props = { name: "Student Records", alt: "Sender" };
  const { rerender } = render(<Avatar {...props} />);
  expect(screen.getByRole("img").textContent).toBe("SR");
  rerender(<Avatar {...props} src="/portrait.jpg" />);
  expect(screen.getByRole("img").getAttribute("src")).toBe("/portrait.jpg");
  fireEvent.error(screen.getByRole("img"));
  expect(screen.getByRole("img").textContent).toBe("SR");
  rerender(<Avatar {...props} src="/new.jpg" />);
  expect(screen.getByRole("img").getAttribute("src")).toBe("/new.jpg");
});
