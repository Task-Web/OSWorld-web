let orderData;

document.addEventListener('DOMContentLoaded', async () => {
    const status = document.getElementById('receiptStatus');
    try {
        const number = getURLParams().orderNumber;
        if (!number) throw new Error('Missing order number');
        const receipt = await window.eventixApi.getReceipt(number);
        orderData = receipt.order;
        displayOrderDetails();
        initButtons();
        populatePrintTemplate();
        updateNavigationLinks();
        status.hidden = true;
        document.getElementById('printTemplate').hidden = false;
        document.querySelector('.confirmation-container').hidden = false;
    } catch {
        status.textContent = 'Unable to load your order. Refresh the page to try again.';
    }
});

/**
 * Display order details on page
 */
function displayOrderDetails() {
    // Order number
    document.getElementById('orderNumber').textContent = orderData.orderNumber;

    // Event details
    document.getElementById('eventName').textContent = orderData.eventName;
    document.getElementById('eventDateTime').textContent = orderData.eventDateTime;
    document.getElementById('venueName').textContent = orderData.venueName;

    // Ticket details
    document.getElementById('ticketQuantity').textContent = `${orderData.quantity} Ticket${orderData.quantity > 1 ? 's' : ''}`;

    // Display seat list
    const seatsList = document.getElementById('seatsList');
    seatsList.innerHTML = '';
    orderData.seatDetails.forEach(seat => {
        const seatItem = document.createElement('div');
        seatItem.className = 'seat-item';

        const seatInfo = document.createElement('span');
        seatInfo.className = 'seat-item-info';
        seatInfo.textContent = `Section ${seat.section}, Row ${seat.row}, Seat ${seat.seatNumber}`;

        const seatPrice = document.createElement('span');
        seatPrice.className = 'seat-item-price';
        seatPrice.textContent = `$${formatPrice(seat.price || 0)}`;

        seatItem.appendChild(seatInfo);
        seatItem.appendChild(seatPrice);
        seatsList.appendChild(seatItem);
    });

    // Payment details
    document.getElementById('cardholderName').textContent = orderData.cardholderName;
    document.getElementById('cardInfo').textContent = `${orderData.cardType} •••• ${orderData.cardLast4}`;
    document.getElementById('ticketSubtotal').textContent = `$${formatPrice(orderData.ticketSubtotal)}`;
    document.getElementById('serviceFee').textContent = `$${formatPrice(orderData.serviceFee)}`;
    document.getElementById('taxes').textContent = `$${formatPrice(orderData.taxes)}`;
    document.getElementById('totalPaid').textContent = `$${formatPrice(orderData.totalPaid)}`;

    // Insurance
    if (orderData.insurance) {
        document.getElementById('insuranceInfo').classList.remove('hidden');
    }
}

/**
 * Populate print template with order data
 */
function populatePrintTemplate() {
    document.getElementById('printOrderNumber').textContent = orderData.orderNumber;
    document.getElementById('printEventName').textContent = orderData.eventName;
    document.getElementById('printEventDateTime').textContent = orderData.eventDateTime;
    document.getElementById('printVenueName').textContent = orderData.venueName;
    document.getElementById('printTicketQuantity').textContent = `${orderData.quantity} Ticket${orderData.quantity > 1 ? 's' : ''}`;

    // Display seat list in print template
    const printSeatsList = document.getElementById('printSeatsList');
    printSeatsList.innerHTML = '';
    orderData.seatDetails.forEach(seat => {
        const seatPara = document.createElement('p');
        seatPara.innerHTML = `<strong>Section ${seat.section}, Row ${seat.row}, Seat ${seat.seatNumber}</strong> - $${formatPrice(seat.price || 0)}`;
        printSeatsList.appendChild(seatPara);
    });

    document.getElementById('printCardholderName').textContent = orderData.cardholderName;
    document.getElementById('printCardInfo').textContent = `${orderData.cardType} •••• ${orderData.cardLast4}`;
    document.getElementById('printTicketSubtotal').textContent = `$${formatPrice(orderData.ticketSubtotal)}`;
    document.getElementById('printServiceFee').textContent = `$${formatPrice(orderData.serviceFee)}`;
    document.getElementById('printTaxes').textContent = `$${formatPrice(orderData.taxes)}`;
    document.getElementById('printTotalPaid').textContent = `$${formatPrice(orderData.totalPaid)}`;

    const metadata = buildMetadataPayload();
    const metadataEl = document.getElementById('pdfMetadata');
    if (metadataEl) {
        metadataEl.textContent = `TM_META_START${metadata}TM_META_END`;
    }
}

/**
 * Initialize button handlers
 */
function initButtons() {
    // Download PDF button
    document.getElementById('downloadPdfBtn').addEventListener('click', () => {
        downloadPDF();
    });

    // Email confirmation button
    document.getElementById('emailConfirmationBtn').addEventListener('click', () => {
        emailConfirmation();
    });
}

/**
 * Download PDF (using print dialog)
 */
function downloadPDF() {
    // Set document title for PDF filename
    document.title = `Eventix_Confirmation_${orderData.orderNumber}`;

    // Trigger print dialog
    window.print();

    // Reset title
    setTimeout(() => {
        document.title = 'Order Confirmation - Eventix';
    }, 1000);
}

/**
 * Email confirmation
 */
function emailConfirmation() {
    alert(`Confirmation email has been sent to your registered email address.\n\nOrder Number: ${orderData.orderNumber}\n\nPlease check your inbox and spam folder.`);
}

/**
 * Build base64-encoded metadata payload for PDF extraction
 * @returns {string} base64 metadata
 */
function buildMetadataPayload() {
    const payload = {
        orderNumber: orderData.orderNumber,
        concertId: orderData.concertId,
        eventName: orderData.eventName,
        eventDateTime: orderData.eventDateTime,
        venueName: orderData.venueName,
        quantity: orderData.quantity,
        seatDetails: orderData.seatDetails,
        ticketSubtotal: orderData.ticketSubtotal,
        serviceFee: orderData.serviceFee,
        taxes: orderData.taxes,
        totalPaid: orderData.totalPaid,
        cardholderName: orderData.cardholderName,
        cardLast4: orderData.cardLast4,
        cardType: orderData.cardType,
        insurance: orderData.insurance,
        generatedAtUTC: new Date().toISOString()
    };

    const json = JSON.stringify(payload);
    return btoa(unescape(encodeURIComponent(json)));
}

/**
 * Update navigation links based on order data
 */
function updateNavigationLinks() {
    const viewMoreLink = document.getElementById('viewMoreEventsLink');
    if (viewMoreLink) {
        const artistParam = encodeURIComponent(orderData.eventName.split(' ')[0] || '');
        viewMoreLink.href = `artist.html?artist=${artistParam}`;
    }
}

/**
 * Format price with commas
 */
function formatPrice(amount) {
    return amount.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}
