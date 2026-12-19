"use client";
import { useState } from "react";
type Row = Record<string, any>;
type Save = (action: string, value: Row) => Promise<void>;

export function RowsEditor({
  columns,
  rows,
  onChange,
  booleans = [],
}: {
  columns: string[];
  rows: Row[];
  onChange: (rows: Row[]) => void;
  booleans?: string[];
}) {
  function update(index: number, key: string, value: unknown) {
    onChange(
      rows.map((row, i) => (i === index ? { ...row, [key]: value } : row)),
    );
  }
  return (
    <>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {columns.map((key) => (
                <th key={key}>{key.replaceAll("_", " ")}</th>
              ))}
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                {columns.map((key) => (
                  <td key={key}>
                    {booleans.includes(key) ? (
                      <input
                        type="checkbox"
                        aria-label={`${key} row ${index + 1}`}
                        checked={row[key] === true}
                        onChange={(e) => update(index, key, e.target.checked)}
                      />
                    ) : (
                      <input
                        aria-label={`${key} row ${index + 1}`}
                        value={
                          Array.isArray(row[key])
                            ? row[key].join(";")
                            : String(row[key] ?? "")
                        }
                        onChange={(e) => update(index, key, e.target.value)}
                      />
                    )}
                  </td>
                ))}
                <td>
                  <button
                    type="button"
                    onClick={() => onChange(rows.filter((_, i) => i !== index))}
                  >
                    Remove row {index + 1}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button
        type="button"
        onClick={() =>
          onChange([
            ...rows,
            Object.fromEntries(
              columns.map((key) => [key, booleans.includes(key) ? false : ""]),
            ),
          ])
        }
      >
        Add row
      </button>
    </>
  );
}
export function Worksheet({ data, save }: { data: Row; save: Save }) {
  const [table, setTable] = useState(""),
    [rows, setRows] = useState<Row[]>([]);
  return (
    <>
      <label>
        Worksheet{" "}
        <select
          value={table}
          onChange={(e) => {
            setTable(e.target.value);
            setRows(structuredClone(data.tables[e.target.value] || []));
          }}
        >
          <option value="">Select worksheet</option>
          {Object.keys(data.table_columns).map((key) => (
            <option key={key}>{key}</option>
          ))}
        </select>
      </label>
      {table && (
        <>
          <RowsEditor
            columns={data.table_columns[table]}
            rows={rows}
            onChange={setRows}
          />
          <button onClick={() => save("review", { table, rows })}>
            Save worksheet
          </button>
        </>
      )}
    </>
  );
}
export function Journal({ data, save }: { data: Row; save: Save }) {
  const [lines, setLines] = useState<Row[]>([
    { account: "", debit: "", credit: "" },
    { account: "", debit: "", credit: "" },
  ]);
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        const fields = Object.fromEntries(new FormData(e.currentTarget));
        await save("journal", {
          ...fields,
          source_ids: String(fields.source_ids)
            .split(";")
            .map((x) => x.trim())
            .filter(Boolean),
          lines: lines.map((r) => ({
            ...r,
            debit: r.debit || "0",
            credit: r.credit || "0",
          })),
        });
      }}
    >
      <div className="form-fields">
        <label>
          Journal ID
          <input name="id" required />
        </label>
        <label>
          Entity
          <select name="entity">
            {Object.keys(data.entities).map((id) => (
              <option key={id}>{id}</option>
            ))}
          </select>
        </label>
        <label>
          Period
          <select name="period">
            {Object.keys(data.periods).map((id) => (
              <option key={id}>{id}</option>
            ))}
          </select>
        </label>
        <label>
          Date
          <input type="date" name="date" required />
        </label>
        <label>
          Purchase reference
          <input name="family" required />
        </label>
        <label>
          Source IDs, separated by semicolons
          <input name="source_ids" required />
        </label>
      </div>
      <RowsEditor
        columns={["account", "debit", "credit"]}
        rows={lines}
        onChange={setLines}
      />
      <button type="submit">Post journal</button>
    </form>
  );
}
export function Decision({ data, save, family: selectedFamily }: { data: Row; save: Save; family?: string }) {
  const [family, setFamily] = useState(selectedFamily ?? ""),
    [comparisons, setComparisons] = useState<Row[]>([]),
    [tax, setTax] = useState<Row[]>([]);
  const flags = [
    "eligibility",
    "readiness",
    "arrival_feasibility",
    "fulfilment_feasibility",
    "selected",
  ];
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        const values = new FormData(e.currentTarget);
        const ids = values.getAll("sources");
        values.delete("sources");
        const source_refs = ids.map((id) => {
          const item = data.sources.find(
            (r: Row) => `${r.source_id}:${r.version}` === id,
          );
          return { source_id: item.source_id, version: item.version };
        });
        await save("record_decision", {
          ...Object.fromEntries(values),
          family,
          source_refs,
          comparisons: comparisons.map((row) =>
            Object.fromEntries(
              Object.entries(row).filter(
                ([key, value]) => flags.includes(key) || value !== "",
              ),
            ),
          ),
          tax_assessments: tax.map((row) => ({
            ...row,
            reason_codes: String(row.reason_codes || "")
              .split(";")
              .filter(Boolean),
          })),
        });
      }}
    >
      {!selectedFamily && <label>
        Purchase
        <select
          value={family}
          onChange={(e) => setFamily(e.target.value)}
          required
        >
          <option value="">Select purchase</option>
          {Object.keys(data.transactions).map((id) => (
            <option key={id}>{id}</option>
          ))}
        </select>
      </label>}
      <div className="form-fields">
        {[
          "selected_quote",
          "reason",
          "uncertainty",
          "quota_basis",
          "quota_rate",
          "order_date",
          "receipt_date",
          "version_conclusion",
        ].map((key) => (
          <label key={key}>
            {key.replaceAll("_", " ")}
            <input name={key} />
          </label>
        ))}
      </div>
      <h4>Payment alternatives</h4>
      <RowsEditor
        columns={[
          "quote_id",
          ...flags,
          "economic_cost",
          "cash_requirement",
          "delay_loss",
        ]}
        booleans={flags}
        rows={comparisons}
        onChange={setComparisons}
      />
      {comparisons.map((row, index) => (
        <fieldset key={index}>
          <legend>
            Cost breakdown · {row.quote_id || `alternative ${index + 1}`}
          </legend>
          <RowsEditor
            columns={["component", "amount"]}
            rows={Object.entries(row.cost_components || {}).map(
              ([component, amount]) => ({ component, amount }),
            )}
            onChange={(values) =>
              setComparisons(
                comparisons.map((entry, i) =>
                  i === index
                    ? {
                        ...entry,
                        cost_components: Object.fromEntries(
                          values.map((value) => [
                            value.component,
                            value.amount,
                          ]),
                        ),
                      }
                    : entry,
                ),
              )
            }
          />
        </fieldset>
      ))}
      <h4>Tax assessments</h4>
      <RowsEditor
        columns={["rule", "eligible", "rule_source", "reason_codes"]}
        booleans={["eligible"]}
        rows={tax}
        onChange={setTax}
      />
      <label>
        Supporting document versions
        <select name="sources" multiple size={6}>
          {data.sources
            .filter((r: Row) => r.family === family || r.family === "ALL")
            .map((r: Row) => (
              <option
                key={`${r.source_id}:${r.version}`}
                value={`${r.source_id}:${r.version}`}
              >
                {r.source_id} · version {r.version}
              </option>
            ))}
        </select>
      </label>
      <button type="submit">Save decision</button>
    </form>
  );
}
