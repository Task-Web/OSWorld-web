const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const test = require('node:test');
const { runInNewContext } = require('node:vm');

const script = readFileSync(join(__dirname, '../static/app.js'), 'utf8');

function render(claim) {
  return runInNewContext(
    script + '\nS = {rules: {currency: "GBP"}}; financialPage(sampleClaim);',
    {
      sampleClaim: claim,
      document: { addEventListener() {} },
      window: { addEventListener() {} },
      setInterval() {},
      fetch: () => new Promise(() => {}),
    },
  );
}

function revisedClaim() {
  return {
    id: 'C01',
    status: 'Open',
    assessment: { version: 2 },
    assessment_current: true,
    financials: {
      net_cents: 143190, paid_cents: 143190, processing_cents: 0, remaining_cents: 0,
    },
    approvals: [{
      id: 'APR-1', assessment_version: 1, amount_cents: 143190,
      cumulative_cents: 143190, authority: 'Adjuster', status: 'Superseded',
    }],
    payments: [{
      id: 'PAY-1', approval_id: 'APR-1', amount_cents: 143190,
      status: 'Succeeded', receipt: 'BANK-PAY-1',
    }],
  };
}

test('A revised assessment with the same cleared amount needs no further payment', () => {
  const page = render(revisedClaim());
  assert.match(page, /APR-1/);
  assert.match(page, /BANK-PAY-1/);
  assert.match(page, /The assessed amount has cleared/);
  assert.doesNotMatch(page, /id="(?:approval|payment)-form"/);
});

test('An outstanding difference uses the current matching approval', () => {
  const claim = revisedClaim();
  claim.financials.net_cents += 3500;
  claim.financials.remaining_cents = 3500;
  assert.match(render(claim), /id="approval-form"/);
  assert.doesNotMatch(render(claim), /id="payment-form"/);

  claim.approvals.push({
    id: 'APR-2', assessment_version: 2, amount_cents: 3500,
    cumulative_cents: 146690, authority: 'Adjuster', status: 'Pending',
  });
  assert.doesNotMatch(render(claim), /id="(?:approval|payment)-form"/);

  claim.approvals.at(-1).status = 'Approved';
  const approved = render(claim);
  assert.doesNotMatch(approved, /id="approval-form"|<option value="APR-1"/);
  assert.match(approved, /id="payment-form"/);
  assert.match(approved, /<option value="APR-2"/);
});
