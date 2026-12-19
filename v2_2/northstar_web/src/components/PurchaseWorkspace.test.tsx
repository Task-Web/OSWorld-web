import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  DocumentDetail,
  PurchaseDetail,
  PurchaseList,
  ReceivingList,
  type Purchase,
  type Source,
} from "./PurchaseWorkspace";

const first: Purchase = {
  key: "WR-723",
  record: {
    id: "WR-723",
    purchase_ref: "PO-SG-61387",
    vendor: "East Quay Instruments",
    material: "Water-quality probes",
    quantity: 12,
    status: "Received",
    received: true,
  },
};
const second: Purchase = {
  key: "WR-929",
  record: {
    ...first.record,
    id: "WR-929",
    purchase_ref: "PO-SG-61388",
    material: "Portable turbidity meters",
    status: "Signed",
    received: false,
    delivered: true,
  },
};
const receipt: Source = {
  source_id: "R-639",
  kind: "acceptance",
  family: first.key,
  version: 2,
  signature_status: "Signed",
  payload: { subject: "Warehouse receipt", received_quantity: 12 },
};
const longText =
  "Packaging verified. ".repeat(1600) + " PO-SG-61387. End of manifest.";
const manifest: Source = {
  source_id: "DOCK-693",
  kind: "delivery",
  family: "ALL",
  version: 1,
  payload: {
    subject: "Dispatch manifest",
    text: longText,
    attachments: [{ name: "inspection.txt", url: "/api/files/a1" }],
  },
};
const falsePrefix: Source = {
  source_id: "NOTICE-613879",
  kind: "delivery",
  family: "ALL",
  version: 1,
  payload: {
    subject: "Other warehouse",
    text: "PO-SG-613879 never mentions the first order.",
  },
};

describe("purchase orders and receiving evidence", () => {
  it("filters by supplier and item and opens the purchase using its transaction key", () => {
    const onOpen = vi.fn();
    render(<PurchaseList purchases={[first, second]} onOpen={onOpen} />);
    fireEvent.change(
      screen.getByRole("textbox", { name: "Search purchases" }),
      { target: { value: "turbidity" } },
    );
    expect(
      screen.queryByRole("button", { name: "PO-SG-61387" }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "PO-SG-61388" }));
    expect(onOpen).toHaveBeenCalledWith("WR-929");
  });

  it("distinguishes linked receipts from public reference citations and ignores longer lookalike IDs", () => {
    const onOpenDocument = vi.fn();
    const sources = [receipt, manifest, falsePrefix];
    const { rerender } = render(
      <PurchaseDetail
        purchase={first}
        sources={sources}
        actions={null}
        onOpenDocument={onOpenDocument}
      />,
    );
    const receipts = document.querySelector(
      "#purchase-receipts",
    ) as HTMLElement;
    fireEvent.click(
      within(receipts).getByRole("button", { name: "Warehouse receipt" }),
    );
    expect(onOpenDocument).toHaveBeenCalledWith(receipt);
    expect(
      within(receipts).queryByText("Dispatch manifest"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Dispatch manifest" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Other warehouse")).not.toBeInTheDocument();

    rerender(
      <PurchaseDetail
        purchase={second}
        sources={sources}
        actions={null}
        onOpenDocument={onOpenDocument}
      />,
    );
    expect(screen.getByText("Delivered · receipt pending")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Warehouse receipt" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Dispatch manifest" }),
    ).not.toBeInTheDocument();
  });

  it("keeps long text in the detail view and preserves the attachment download", () => {
    const onOpen = vi.fn();
    const { unmount } = render(
      <ReceivingList sources={[manifest, receipt]} onOpen={onOpen} />,
    );
    expect(screen.queryByText(/End of manifest/)).not.toBeInTheDocument();
    fireEvent.change(
      screen.getByRole("textbox", { name: "Search documents" }),
      { target: { value: "End of manifest" } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Dispatch manifest" }));
    expect(onOpen).toHaveBeenCalledWith(manifest);
    unmount();
    render(
      <DocumentDetail
        source={manifest}
        purchases={[first]}
        onOpenPurchase={vi.fn()}
      />,
    );
    const body = screen.getByRole("region", { name: "Document text" });
    expect(body).toHaveAttribute("tabindex", "0");
    expect(body).toHaveTextContent("End of manifest.");
    expect(
      screen.getByRole("link", { name: /inspection.txt/ }),
    ).toHaveAttribute("href", "/api/files/a1");
  });

  it("shows historical receipt evidence without changing the posting status", () => {
    const historicalReceipt = {
      ...receipt,
      family: "ALL",
      payload: {
        subject: "Completed receipts",
        text: "Accepted PO-SG-61388 on 1 October.",
      },
    };
    const onOpen = vi.fn();
    render(
      <PurchaseDetail
        purchase={second}
        sources={[historicalReceipt, receipt, falsePrefix]}
        actions={null}
        onOpenDocument={onOpen}
      />,
    );
    expect(screen.getByText("Delivered · receipt pending")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /View receiving evidence/ }),
    ).toHaveAttribute("href", "#purchase-receiving-evidence");
    const evidence = document.getElementById("purchase-receiving-evidence")!;
    fireEvent.click(within(evidence).getByRole("button", { name: "Completed receipts" }));
    expect(onOpen).toHaveBeenCalledWith(historicalReceipt);
    expect(screen.queryByText("Warehouse receipt")).not.toBeInTheDocument();
    expect(screen.queryByText("Other warehouse")).not.toBeInTheDocument();
  });
});
