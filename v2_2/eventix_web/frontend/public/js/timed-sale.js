// Timed inventory extension for the original Eventix canvas and checkout pages.
// getRandomValues works on companion HTTP origins; randomUUID requires HTTPS.
function newClientRequestId() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
}

window.timedSaleState = null;
window.timedSaleHold = null;
function timedSaleNotice(text) {
  let box = document.getElementById('timedSaleNotice');
  if (!box) {
    box = document.createElement('div');
    box.id = 'timedSaleNotice';
    box.setAttribute('role', 'status');
    box.style.cssText = 'margin:16px;padding:16px;border:1px solid #d6a54a;border-radius:8px;background:#fff5da;white-space:pre-wrap;';
    document.querySelector('.main-nav')?.after(box);
  }
  box.textContent = text;
}
function renderTimedAccount(state) {
  if (!state?.account) return;
  const a=state.account;
  let panel=document.getElementById('timedAccountPanel');
  if(!panel){
    panel=document.createElement('section');panel.id='timedAccountPanel';
    panel.setAttribute('aria-label','Signed-in buying account and purchase information');
    panel.style.cssText='margin:12px 16px;padding:14px 18px;border:2px solid '+(a.id==='account-a'?'#2454a6':'#167d72')+';border-radius:10px;background:#f4f8ff;color:#17253f;font:14px/1.6 Arial,sans-serif;';
    const identity=document.createElement('strong');identity.id='timedAccountIdentity';
    const quota=document.createElement('p');quota.id='timedAccountQuota';quota.style.margin='4px 0';
    const rules=document.createElement('details');const summary=document.createElement('summary');summary.id='timedPurchaseSummary';
    const text=document.createElement('p');text.id='timedPurchaseRules';rules.append(summary,text);
    panel.append(identity,quota,rules);
    const checkout = document.querySelector('.checkout-page .order-summary');
    const anchor = document.querySelector('.main-nav,header');
    if (checkout) { rules.insertBefore(quota, text); checkout.prepend(panel); }
    else if (anchor) anchor.after(panel);
    else document.body.prepend(panel);
  }
  document.getElementById('timedAccountIdentity').textContent='Signed in as '+a.name;
  document.getElementById('timedAccountQuota').textContent=state.event.eventName+' · Purchased '+a.purchased+' / Held '+a.held+' / Limit '+a.limit+' · Remaining '+a.remaining;
  document.getElementById('timedPurchaseSummary').textContent = document.body.classList.contains('checkout-page')
    ? 'Purchase information · '+a.limit+'-ticket limit'
    : 'Purchase information · Limit '+a.limit+' tickets per account for this concert';
  document.getElementById('timedPurchaseRules').textContent='Confirmed purchases and active holds share this account limit, including protected resale. Opening more tabs or refreshing does not reset it. Release or expiry returns held quota; payment turns held quota into purchased quota. Other authorized accounts share the same live inventory and trip budget, but have their own quota. Orders and holds belong to the buying account.';
  const previous=window.timedAccountTitleSuffix;let base=document.title;if(previous&&base.endsWith(previous))base=base.slice(0,-previous.length);const suffix=' — '+a.name;document.title=base+suffix;window.timedAccountTitleSuffix=suffix;
}
async function refreshTimedSale() {
  window.timedSaleState = await apiRequest('/timed-sale');
  renderTimedAccount(window.timedSaleState);
  return window.timedSaleState;
}
function timedPaymentUrl(hold) {
  return 'payment.html?' + new URLSearchParams({
    concertId: hold.quote.concertId,
    holdId: hold.id,
    quantity: hold.quote.quantity,
    seatDetails: JSON.stringify(hold.quote.seatDetails),
    eventName: hold.quote.eventName,
    eventDateTime: hold.quote.eventDateTime,
    venueName: hold.quote.venueName,
    price: hold.quote.pricePerTicket
  });
}
function timedConfirmationUrl(order) {
  return 'confirmation.html?' + new URLSearchParams({
    concertId: order.concertId,
    orderId: order.id,
    timed: '1'
  });
}
async function initTimedSeats() {
  if (!window.eventixState?.timedSale) return;
  document.querySelector('.fee-notice').textContent = 'Seat prices exclude the service fee. Checkout shows the complete fee-inclusive total; no additional tax. Verified Resale tickets are sold as the listed pair.';
  document.getElementById('checkoutBtn').textContent = 'Lock pair and checkout';
  const status = document.createElement('div');
  status.id = 'timedSaleStatus';
  status.style.cssText = 'margin:16px;padding:16px;border-radius:8px;background:#eff5ff;';
  const timer = document.createElement('p');
  timer.id = 'timedSaleClock';
  const holds = document.createElement('div');
  status.append(timer, holds);
  document.querySelector('.event-header').after(status);
  let refreshing = false,
    lastInventory = '',
    pricesOpened = false;
  const refresh = async () => {
    if (refreshing) return;
    refreshing = true;
    try {
      const state = await refreshTimedSale();
      const seconds = Math.ceil(state.remaining);
      timer.textContent = state.phase === 'waiting' ? 'Waiting for the announced sale to start.' : state.phase === 'preparation' ? `Sale opens in ${seconds}s. Lock primary tickets within ${state.windowSeconds}s of opening; pay each protected hold within ${state.holdSeconds}s. ${state.preview}` : state.phase === 'sale' ? `Primary tickets: lock within ${seconds}s. Each successful hold protects its seats for ${state.holdSeconds}s.` : 'Primary ticket locking has closed. Existing holds can still be paid before their own expiry.';
      timer.textContent += state.resalePhase === 'closed' ? ' Resale purchasing has closed.' : ` Protected resale remains available until the task deadline (in ${Math.max(0, Math.ceil(state.taskDeadlineSeconds-state.elapsed))}s), subject to stock and quote validity. All payments must finish by that deadline.`;
      if (state.events?.length) {
        const other=state.events.find(e=>e.id!==state.concertId);
        timer.textContent += ` Shared budget $${state.totalBudget}; orders plus active holds across both shows: $${state.totalCommitted}. ${other.eventName} uses ${other.checkoutSite}; ${state.elapsed<other.opensAt?'opens in '+Math.ceil(other.opensAt-state.elapsed)+'s':'its primary locking window '+(state.elapsed<other.opensAt+other.windowSeconds?'is open':'has closed')}.`;
      }
      if (!pricesOpened && Object.keys(state.quotes).length) {
        pricesOpened = true;
        const values = Object.values(state.quotes).map(q => q.price),
          min = Math.min(...values),
          max = Math.max(...values);
        seatsState.priceRange = {
          min,
          max
        };
        for (const id of ['priceMinSlider', 'priceMaxSlider']) {
          const slider = document.getElementById(id);
          slider.min = min;
          slider.max = max;
          slider.value = id === 'priceMinSlider' ? min : max;
        }
        document.getElementById('priceMinDisplay').textContent = formatPrice(min);
        document.getElementById('priceMaxDisplay').textContent = formatPrice(max);
      }
      const signature = JSON.stringify(state.quotes) + state.phase + state.resalePhase;
      if (lastInventory !== signature) {
        lastInventory = signature;
        for (const list of mapState.seats.values()) for (const seat of list) {
          const quote = state.quotes[seat.id];
          seat.price = quote?.price || 0;
              seat.ticketType = quote?.source === "verified_resale" ? "Verified Resale" : "Standard Ticket";
          seat.status = (quote?.source === 'verified_resale' ? state.resalePhase === 'sale' : state.phase === 'sale') && quote?.status === 'available' && !['facebook', 'xiaohongshu'].includes(quote.source) ? seatsState.selectedSeats.some(s => s.id === seat.id) ? 'selected' : 'available' : 'unavailable';
        }
        seatsState.selectedSeats = seatsState.selectedSeats.filter(s => s.status === 'selected');
        seatsState.availableSeats = [...mapState.seats.values()].flat().filter(s => ['available', 'selected'].includes(s.status));
        renderSeatMap();
        renderTicketCards();
        updateCart();
      }
      document.getElementById('checkoutBtn').disabled = state.phase !== 'sale' && state.resalePhase !== 'sale';
      holds.replaceChildren();
      const orders = document.createElement('a');
      orders.href = 'orders.html';
      orders.textContent = 'My orders / check payment status';
      holds.append(orders);
      for (const hold of state.holds.filter(h => h.state === 'active')) {
        const item = document.createElement('p');
        item.textContent = `Hold ${hold.id}: ${hold.seats.join(', ')} · $${hold.cost.toFixed(2)} · hold expires in ${Math.max(0, Math.ceil(hold.expires - state.elapsed))}s `;
        const link = document.createElement('a');
        link.href = timedPaymentUrl(hold);
        link.textContent = 'Continue payment';
        const release = document.createElement('button');
        release.textContent = 'Release hold';
        release.style.marginLeft = '12px';
        release.onclick = async () => {
          try {
            await apiRequest('/timed-sale/release', {
              method: 'POST',
              body: JSON.stringify({
                holdId: hold.id
              })
            });
            await refresh();
          } catch (e) {
            timedSaleNotice(e.message);
          }
        };
        item.append(link, release);
        holds.append(item);
      }
    } catch (e) {
      timedSaleNotice('Availability could not be refreshed: ' + e.message);
    } finally {
      refreshing = false;
    }
  };
  await refresh();
  setInterval(refresh, 1000);
}
async function timedCheckout() {
  const button = document.getElementById('checkoutBtn');
  button.disabled = true;
  try {
    const hold = await apiRequest('/timed-sale/hold', {
      method: 'POST',
      body: JSON.stringify({
        seatIds: seatsState.selectedSeats.map(s => s.id)
      })
    });
    window.location.href = timedPaymentUrl(hold);
  } catch (e) {
    timedSaleNotice(e.message);
    clearCart();
    await refreshTimedSale();
  } finally {
    button.disabled = window.timedSaleState?.phase !== 'sale' && window.timedSaleState?.resalePhase !== 'sale';
  }
}
async function initTimedPayment() {
  const params = getURLParams();
  if (!params.holdId) return false;
  const state = await refreshTimedSale();
  window.timedSaleHold = state.holds.find(h => h.id === params.holdId);
  if (!window.timedSaleHold) throw Error('Hold not found. Check My orders before another purchase.');
  let key = sessionStorage.getItem('eventix-pay-' + params.holdId);
  if (!key) {
    key = 'PAY-' + newClientRequestId();
    sessionStorage.setItem('eventix-pay-' + params.holdId, key);
  }
  const status = document.createElement('div');
  status.className = 'checkout-reference';
  const reference = document.createElement('details');
  const referenceTitle = document.createElement('summary');
  referenceTitle.textContent = 'Payment reference';
  const referenceText = document.createElement('p');
  referenceText.textContent = `Hold: ${window.timedSaleHold.id}. Checkout identifier: ${key}.`;
  reference.append(referenceTitle, referenceText);
  status.append(reference);
  const link = document.createElement('a');
  link.href = 'orders.html?requestId=' + encodeURIComponent(key);
  link.textContent = 'My orders / check payment status';
  status.append(link);
  document.querySelector('.event-info-box').before(status);
  document.getElementById('cancelOrderLink').addEventListener('click', async e => {
    e.preventDefault();
    if (!confirm('Release this held pair?')) return;
    try {
      await apiRequest('/timed-sale/release', {
        method: 'POST',
        body: JSON.stringify({
          holdId: params.holdId
        })
      });
      window.location.href = 'seats.html?concertId=' + encodeURIComponent(params.concertId);
    } catch (error) {
      timedSaleNotice(error.message);
    }
  });
  const update = async () => {
    try {
      const current = await refreshTimedSale();
      const hold = current.holds.find(h => h.id === params.holdId);
      timeRemaining = hold?.state === 'active' ? Math.max(0, Math.ceil(hold.expires - current.elapsed)) : 0;
      updateTimerDisplay();
      if (hold?.state === 'expired') {
        document.getElementById('placeOrderBtn').disabled = true;
        timedSaleNotice('Your hold expired. No payment can be made for this hold.');
      }
    } catch (e) {
      timedSaleNotice(e.message);
    }
  };
  await update();
  setInterval(update, 1000);
  return true;
}
async function timedPlaceOrder() {
  const form = document.getElementById('paymentForm');
  if (!form.checkValidity()) {
    form.reportValidity();
    return;
  }
  const button = document.getElementById('placeOrderBtn');
  button.disabled = true;
  showLoadingModal();
  try {
    const params = getURLParams(),
      payment = getPaymentSnapshot(form);
    const order = await apiRequest('/timed-sale/pay', {
      method: 'POST',
      body: JSON.stringify({
        holdId: params.holdId,
        requestId: sessionStorage.getItem('eventix-pay-' + params.holdId),
        formData: payment.formData,
        insurance: payment.insurance,
        termsAgreed: document.getElementById('agreeTerms').checked
      })
    });
    window.location.href = timedConfirmationUrl(order);
  } catch (e) {
    timedSaleNotice(e.message);
  } finally {
    hideLoadingModal();
    button.disabled = !document.getElementById('agreeTerms').checked;
  }
}
async function loadTimedConfirmation() {
  const state = await refreshTimedSale(),
    order = state.orders.find(o => o.id === getURLParams().orderId);
  if (!order) throw Error('No confirmed backend order with this ID.');
  orderData = {
    ...orderData,
    ...order,
    orderNumber: order.id,
    totalPaid: order.cost,
    cardholderName: 'Loren Ipsum',
    cardLast4: '2345',
    cardType: 'CARD',
    insurance: false
  };
  return order;
}
