import { render, screen } from "@testing-library/react";
import { beforeEach, vi } from "vitest";
const mode = vi.hoisted(() => ({ teacher: false }));
vi.mock("../teacherMode", () => ({ get TEACHER_MODE() { return mode.teacher; } }));
beforeEach(() => { mode.teacher = false; });
import { EmailBody } from "./ThreadView";

describe("EmailBody", () => {
  it("renders plain text bodies without collapsing lines", () => {
    const { container } = render(<EmailBody body={"Line 1\nLine 2"} bodyFormat="text" />);

    expect(screen.getByText(/Line 1/)).toBeInTheDocument();
    expect(screen.queryByTitle("email-body")).not.toBeInTheDocument();
    expect(container.querySelector(".whitespace-pre-wrap")).toBeInTheDocument();
  });

  it("treats angle-bracket email addresses as plain text", () => {
    render(<EmailBody body={"Alice <alice@example.com>\nFollow up"} />);

    expect(screen.getByText(/alice@example\.com/)).toBeInTheDocument();
    expect(screen.queryByTitle("email-body")).not.toBeInTheDocument();
  });

  it("renders HTML bodies inside the iframe path", () => {
    render(<EmailBody body="<div>Hello<br>world</div>" />);

    const iframe = screen.getByTitle("email-body");
    expect(iframe).toBeInTheDocument();
    expect(iframe.getAttribute("srcdoc")).toContain("Hello");
    expect(iframe).not.toHaveAttribute("sandbox");
  });

  it("keeps plain-text URLs as text in the default application", () => {
    render(<EmailBody body="See https://example.test/course" bodyFormat="text" />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("links teacher text URLs and sandboxes teacher HTML", () => {
    mode.teacher = true;
    const view = render(<EmailBody body="See https://example.test/course" bodyFormat="text" />);
    expect(screen.getByRole("link")).toHaveAttribute("href", "https://example.test/course");
    view.rerender(<EmailBody body="<b>Course</b>" bodyFormat="html" />);
    expect(screen.getByTitle("email-body")).toHaveAttribute("sandbox", "allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-top-navigation-by-user-activation");
  });
});
