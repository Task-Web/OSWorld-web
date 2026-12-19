'use strict';
const offerParams = new URLSearchParams(location.search);
const offerId = offerParams.get('offerId');
let reviewedQuote = null, offerTimer = null;
let updateReviewState = () => {};
const reviewStatus = document.getElementById('quoteStatus');
const accept = document.getElementById('acceptQuote');
async function reviewLatest() {
  accept.disabled = true;
  try {
    const quote = await apiRequest('/timed-sale/offer-quote', {
      method: 'POST', body: JSON.stringify({offerId})
    });
    await refreshTimedSale();
    reviewedQuote = quote;
    const box = document.getElementById('quoteDetails');
    box.replaceChildren();
    for (const line of [quote.eventName || 'Bruno Mars', quote.eventDate || '',
      quote.venueName || '', `Seats: ${quote.seats.join(' and ')}`,
      `Both tickets: $${quote.ticketSubtotal}`, `Eventix fees: $${quote.serviceFee}`,
      `Complete total: $${quote.total} ${quote.currency}`, `Quote version: ${quote.version}`, `All purchases must finish by the task deadline (${quote.taskDeadlineSeconds}s from task start). Holds last up to 120s and cannot extend that deadline.`]) {
      const paragraph = document.createElement('p');
      paragraph.textContent = line;
      box.append(paragraph);
    }
    const initialElapsed = quote.elapsed, received = performance.now();
    clearInterval(offerTimer);
    updateReviewState = () => {
      const elapsed = initialElapsed + (performance.now() - received) / 1000;
      const remaining = Math.max(0, Math.ceil(quote.expiresAt - elapsed));
      accept.disabled = quote.phase !== 'sale' || !quote.available || remaining === 0;
      const message = !quote.available
        ? 'STOCK_CHANGED: This pair is unavailable. Check your existing holds/orders or choose another pair.'
        : remaining === 0
          ? 'QUOTE_EXPIRED: No seats locked or charged. Review the latest quote and decide whether to accept it.'
          : quote.phase === 'preparation'
            ? `Sale has not opened. Quote v${quote.version} is valid from opening; refresh when the sale opens.`
            : `Quote v${quote.version} is valid for ${remaining}s. Total $${quote.total}; seats are not reserved.`;
      reviewStatus.textContent = message;
    };
    updateReviewState();
    offerTimer = setInterval(updateReviewState, 1000);
  } catch (error) {
    reviewStatus.textContent = error.message;
  }
}
accept.onclick = async () => {
  if (!reviewedQuote) return;
  accept.disabled = true;
  try {
    const hold = await apiRequest('/marketplace/' + reviewedQuote.source + '/reserve', {
      method: 'POST',
      body: JSON.stringify({offerId, quoteId: reviewedQuote.id})
    });
    location.href = timedPaymentUrl(hold);
  } catch (error) {
    reviewStatus.textContent = error.message;
    clearInterval(offerTimer);
    accept.disabled = true;
  }
};
document.getElementById('refreshQuote').onclick = reviewLatest;
reviewLatest();
