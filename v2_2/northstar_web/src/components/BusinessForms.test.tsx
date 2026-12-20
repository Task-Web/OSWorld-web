import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Worksheet, Journal } from "./BusinessForms";
describe("business data entry", () => {
  it("saves edited worksheet cells through the normal command", async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    render(
      <Worksheet
        data={{
          table_columns: { Register: ["item", "amount"] },
          tables: { Register: [{ item: "A", amount: "12" }] },
        }}
        save={save}
      />,
    );
    fireEvent.change(screen.getByRole("combobox"), {
      target: { value: "Register" },
    });
    fireEvent.change(screen.getByLabelText("amount row 1"), {
      target: { value: "19" },
    });
    fireEvent.click(screen.getByText("Save worksheet"));
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith("review", {
        table: "Register",
        rows: [{ item: "A", amount: "19" }],
      }),
    );
  });
  it("posts separate debit and credit lines without requiring JSON entry", async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    render(
      <Journal
        data={{ entities: { ACME: {} }, periods: { April: {} } }}
        save={save}
      />,
    );
    fireEvent.change(screen.getByLabelText("Journal ID"), {
      target: { value: "J1" },
    });
    fireEvent.change(screen.getByLabelText("Date"), {
      target: { value: "2032-04-03" },
    });
    fireEvent.change(screen.getByLabelText("Purchase reference"), {
      target: { value: "P1" },
    });
    fireEvent.change(
      screen.getByLabelText("Source IDs, separated by semicolons"),
      { target: { value: "invoice;receipt" } },
    );
    fireEvent.change(screen.getByLabelText("account row 1"), {
      target: { value: "Inventory" },
    });
    fireEvent.change(screen.getByLabelText("debit row 1"), {
      target: { value: "10" },
    });
    fireEvent.change(screen.getByLabelText("account row 2"), {
      target: { value: "Payable" },
    });
    fireEvent.change(screen.getByLabelText("credit row 2"), {
      target: { value: "10" },
    });
    fireEvent.click(screen.getByText("Post journal"));
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith(
        "journal",
        expect.objectContaining({
          entity: "ACME",
          source_ids: ["invoice", "receipt"],
          lines: [
            { account: "Inventory", debit: "10", credit: "0" },
            { account: "Payable", debit: "0", credit: "10" },
          ],
        }),
      ),
    );
  });
});
