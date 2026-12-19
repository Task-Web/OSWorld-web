// Seat Map Renderer - Canvas-based rendering engine for Eventix Clone

// Canvas and rendering state
const mapState = {
    canvas: null,
    ctx: null,
    miniCanvas: null,
    miniCtx: null,
    seatData: null,
    sections: [],
    seats: new Map(), // sectionId -> array of seat objects
    stage: null,
    viewMode: 'schematic', // 'schematic' or 'detailed'
    initialized: false
};

// Canvas dimensions
const CANVAS_WIDTH = 1200;
const CANVAS_HEIGHT = 900;
const MINI_WIDTH = 200;
const MINI_HEIGHT = 150;

// Base seed for seat availability - change this number to get different seat patterns
const BASE_SEED = 42;

// Seeded random number generator for consistent seat availability
function seededRandom(seed) {
    const x = Math.sin(seed++) * 10000;
    return x - Math.floor(x);
}

/**
 * Initialize the seat map renderer
 * @param {Object} seatData - Seat data from JSON
 */
function initSeatMapRenderer(seatData) {
    if (!seatData) {
        console.error('No seat data provided');
        return;
    }

    mapState.canvas = document.getElementById('seatMapCanvas');
    mapState.ctx = mapState.canvas.getContext('2d');
    mapState.miniCanvas = document.getElementById('miniMapCanvas');
    mapState.miniCtx = mapState.miniCanvas.getContext('2d');

    mapState.seatData = seatData;
    mapState.stage = seatData.stage;
    mapState.sections = seatData.sections;

    // Pre-generate seat grids for all sections
    mapState.sections.forEach(section => {
        const seats = generateSeatGrid(section);
        mapState.seats.set(section.id, seats);
    });

    mapState.initialized = true;

    // Initial render
    renderSeatMap();
    renderMiniMap();
}

/**
 * Main render function for seat map
 */
function renderSeatMap() {
    if (!mapState.initialized) return;

    const ctx = mapState.ctx;

    // Clear canvas
    ctx.clearRect(0, 0, CANVAS_WIDTH, CANVAS_HEIGHT);

    // Save context state
    ctx.save();

    // Apply zoom and pan transforms
    if (typeof zoomState !== 'undefined') {
        ctx.translate(zoomState.offsetX, zoomState.offsetY);
        ctx.scale(zoomState.zoom, zoomState.zoom);
    }

    // Draw stage
    drawStage(mapState.stage);

    // Determine which view to render based on zoom level
    const zoom = (typeof zoomState !== 'undefined') ? zoomState.zoom : 1.0;

    if (zoom < 2.0) {
        // Schematic view: Draw section blocks
        mapState.sections.forEach(section => {
            drawSectionBlock(section);
        });
    } else {
        // Detailed view: Draw individual seats
        mapState.sections.forEach(section => {
            const seats = mapState.seats.get(section.id);
            drawSeatGrid(seats);
        });
    }

    // Optional public venue legend; original maps need no new fields.
    (mapState.seatData.legend || []).forEach((item, index) => {
        const x = 110 + index * 265;
        ctx.fillStyle = item.color;
        ctx.fillRect(x, 853, 17, 17);
        ctx.fillStyle = '#43536b';
        ctx.font = 'bold 15px sans-serif';
        ctx.textAlign = 'left';
        ctx.fillText(item.label, x + 26, 867);
    });

    // Restore context
    ctx.restore();
}

/**
 * Draw the stage
 * @param {Object} stage - Stage configuration
 */
function drawStage(stage) {
    const ctx = mapState.ctx;
    drawStageExtensions(ctx, stage);

    // Stage background
    ctx.fillStyle = '#000000';
    ctx.fillRect(stage.x, stage.y, stage.width, stage.height);

    // Stage border
    ctx.strokeStyle = '#FFFFFF';
    ctx.lineWidth = 3;
    ctx.strokeRect(stage.x, stage.y, stage.width, stage.height);

    // Stage label
    ctx.fillStyle = '#FFFFFF';
    ctx.font = 'bold 24px sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(
        stage.label,
        stage.x + stage.width / 2,
        stage.y + stage.height / 2
    );
}

// A stage can have a runway and polygonal platforms; coordinates use the same
// venue space as the original canvas, zoom controller, and mini-map.
function drawStageExtensions(ctx, stage) {
    (stage.extensions || []).forEach(points => {
        ctx.fillStyle = '#252c3a';
        ctx.beginPath();
        points.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
        ctx.closePath();
        ctx.fill();
    });
}

/**
 * Draw a section block (schematic view)
 * @param {Object} section - Section configuration
 */
function drawSectionBlock(section) {
    const ctx = mapState.ctx;
    const x = section.bounds.x;
    const y = section.bounds.y;
    const width = section.bounds.width;
    const height = section.bounds.height;

    ctx.fillStyle = section.color;
    ctx.beginPath();

    // Check if this is a trapezoid shape
    if (section.shape === 'trapezoid') {
        // Draw trapezoid (narrower at top, wider at bottom)
        const topWidth = section.trapezoidTop || width * 0.8;
        const topOffset = (width - topWidth) / 2;

        // Top left
        ctx.moveTo(x + topOffset, y);
        // Top right
        ctx.lineTo(x + topOffset + topWidth, y);
        // Bottom right
        ctx.lineTo(x + width, y + height);
        // Bottom left
        ctx.lineTo(x, y + height);
        // Close path back to top left
        ctx.closePath();
    } else {
        // Draw rounded rectangle
        const radius = 8;
        ctx.moveTo(x + radius, y);
        ctx.lineTo(x + width - radius, y);
        ctx.arcTo(x + width, y, x + width, y + radius, radius);
        ctx.lineTo(x + width, y + height - radius);
        ctx.arcTo(x + width, y + height, x + width - radius, y + height, radius);
        ctx.lineTo(x + radius, y + height);
        ctx.arcTo(x, y + height, x, y + height - radius, radius);
        ctx.lineTo(x, y + radius);
        ctx.arcTo(x, y, x + radius, y, radius);
        ctx.closePath();
    }

    ctx.fill();

    // Section border
    ctx.strokeStyle = '#FFFFFF';
    ctx.lineWidth = 2;
    ctx.stroke();

    // Section label
    ctx.fillStyle = '#FFFFFF';
    ctx.font = 'bold 14px sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(
        section.displayName,
        x + width / 2,
        y + height / 2
    );
}

/**
 * Generate seat grid for a section
 * @param {Object} section - Section configuration
 * @returns {Array} - Array of seat objects
 */
function generateSeatGrid(section) {
    const seats = [];
    const { rows, seatsPerRow, bounds, priceRange } = section;

    const seatSpacingX = bounds.width / (seatsPerRow + 1);
    const seatSpacingY = bounds.height / (rows + 1);

    for (let row = 0; row < rows; row++) {
        const rowLabel = String.fromCharCode(65 + row); // A, B, C...

        for (let col = 0; col < seatsPerRow; col++) {
            const seatNumber = col + 1;

            // Theater-style numbering: seat 1 at center, odd numbers fan out left,
            // even numbers fan out right. Layout: ...11, 9, 7, 5, 3, 1 | 2, 4, 6, 8, 10, 12...
            const numOddSeats = Math.ceil(seatsPerRow / 2);
            let visualCol;
            if (seatNumber % 2 === 1) {
                // Odd seats: left side, from center outward
                // Seat 1 → rightmost of left half, Seat 3 → one step left, etc.
                visualCol = numOddSeats - 1 - (seatNumber - 1) / 2;
            } else {
                // Even seats: right side, from center outward
                // Seat 2 → leftmost of right half, Seat 4 → one step right, etc.
                visualCol = numOddSeats + (seatNumber / 2 - 1);
            }

            // Calculate seat position
            const x = bounds.x + (visualCol + 1) * seatSpacingX;
            const y = bounds.y + (row + 1) * seatSpacingY;

            // Price varies by row (rows closer to stage are more expensive)
            // row 0 = farthest from stage (min price), last row = closest to stage (max price)
            const rowMultiplier = row / (rows - 1);
            const price = Math.round(
                priceRange.min + (priceRange.max - priceRange.min) * rowMultiplier
            );

            // Default to unavailable; availability is applied from backend state
            const status = 'unavailable';

            seats.push({
                id: `${section.id}_${rowLabel}${seatNumber}`,
                sectionId: section.id,
                sectionName: section.displayName,
                row: rowLabel,
                seatNumber,
                x,
                y,
                radius: 3, // Seat dot radius
                price,
                status,
                ticketType: section.ticketType,
                description: section.description
            });
        }
    }

    return seats;
}

/**
 * Draw seat grid (detailed view)
 * @param {Array} seats - Array of seat objects
 */
function drawSeatGrid(seats) {
    seats.forEach(seat => {
        drawSeat(seat);
    });
}

/**
 * Draw an individual seat
 * @param {Object} seat - Seat object
 */
function drawSeat(seat) {
    const ctx = mapState.ctx;

    // Determine color based on status
    let fillColor;
    if (seat.status === 'available') {
        fillColor = '#3B82F6'; // Blue
    } else if (seat.status === 'unavailable') {
        fillColor = '#9CA3AF'; // Gray
    } else if (seat.status === 'selected') {
        fillColor = '#10B981'; // Green
    }

    // Check if seat is hovered
    const isHovered = (typeof hoveredSeat !== 'undefined') && hoveredSeat && hoveredSeat.id === seat.id;
    const isFocused = (typeof focusedSeatId !== 'undefined') && focusedSeatId === seat.id;

    // Draw seat circle
    ctx.beginPath();
    ctx.arc(seat.x, seat.y, seat.radius, 0, Math.PI * 2);
    ctx.fillStyle = fillColor;
    ctx.fill();

    // Highlight on hover
    if (isHovered) {
        ctx.strokeStyle = '#FFFFFF';
        ctx.lineWidth = 2;
        ctx.stroke();
    }

    if (isFocused) {
        ctx.strokeStyle = '#F59E0B';
        ctx.lineWidth = 2;
        ctx.stroke();
    }

    ctx.closePath();
}

/**
 * Render mini-map overview
 */
function renderMiniMap() {
    if (!mapState.initialized) return;

    const ctx = mapState.miniCtx;

    // Clear mini canvas
    ctx.clearRect(0, 0, MINI_WIDTH, MINI_HEIGHT);

    // Scale factor to fit venue in mini map
    const scaleX = MINI_WIDTH / CANVAS_WIDTH;
    const scaleY = MINI_HEIGHT / CANVAS_HEIGHT;
    const scale = Math.min(scaleX, scaleY);

    ctx.save();
    ctx.scale(scale, scale);

    // Draw stage (smaller)
    const stage = mapState.stage;
    drawStageExtensions(ctx, stage);
    ctx.fillStyle = '#000000';
    ctx.fillRect(stage.x, stage.y, stage.width, stage.height);

    // Draw section blocks
    mapState.sections.forEach(section => {
        ctx.fillStyle = section.color;
        ctx.fillRect(
            section.bounds.x,
            section.bounds.y,
            section.bounds.width,
            section.bounds.height
        );
    });

    ctx.restore();

    // Draw viewport rectangle on mini-map
    if (typeof zoomState !== 'undefined') {
        drawViewportOnMiniMap(scale);
    }
}

/**
 * Draw viewport rectangle on mini-map
 * @param {number} scale - Scale factor
 */
function drawViewportOnMiniMap(scale) {
    const ctx = mapState.miniCtx;

    // Calculate visible area in world coordinates
    const visibleWidth = CANVAS_WIDTH / zoomState.zoom;
    const visibleHeight = CANVAS_HEIGHT / zoomState.zoom;
    const visibleX = -zoomState.offsetX / zoomState.zoom;
    const visibleY = -zoomState.offsetY / zoomState.zoom;

    // Draw rectangle
    ctx.strokeStyle = '#FF0000';
    ctx.lineWidth = 2;
    ctx.strokeRect(
        visibleX * scale,
        visibleY * scale,
        visibleWidth * scale,
        visibleHeight * scale
    );
}

/**
 * Find seat at given world coordinates
 * @param {number} worldX - X coordinate in world space
 * @param {number} worldY - Y coordinate in world space
 * @returns {Object|null} - Seat object or null
 */
function findSeatAtPosition(worldX, worldY) {
    let closestSeat = null;
    let closestDistance = Infinity;
    const clickRadius = 5; // pixels

    mapState.sections.forEach(section => {
        const seats = mapState.seats.get(section.id);
        seats.forEach(seat => {
            const dx = worldX - seat.x;
            const dy = worldY - seat.y;
            const distance = Math.sqrt(dx * dx + dy * dy);

            if (distance < clickRadius && distance < closestDistance) {
                closestSeat = seat;
                closestDistance = distance;
            }
        });
    });

    return closestSeat;
}

/**
 * Find section at given world coordinates
 * @param {number} worldX - X coordinate in world space
 * @param {number} worldY - Y coordinate in world space
 * @returns {Object|null} - Section object or null
 */
function findSectionAtPosition(worldX, worldY) {
    for (const section of mapState.sections) {
        const { x, y, width, height } = section.bounds;
        if (worldX >= x && worldX <= x + width &&
            worldY >= y && worldY <= y + height) {
            return section;
        }
    }
    return null;
}

/**
 * Get all available seats (for ticket listings)
 * @returns {Array} - Array of available seat objects
 */
function getAvailableSeats() {
    const availableSeats = [];

    mapState.sections.forEach(section => {
        const seats = mapState.seats.get(section.id);
        seats.forEach(seat => {
            if (seat.status === 'available') {
                availableSeats.push(seat);
            }
        });
    });

    return availableSeats;
}

/**
 * Sort seats by price (ascending)
 * @param {Array} seats - Array of seat objects
 * @returns {Array} - Sorted array
 */
function sortSeatsByPrice(seats) {
    return [...seats].sort((a, b) => {
        // Primary: price ascending
        if (a.price !== b.price) return a.price - b.price;

        // Secondary: section number ascending
        const numA = parseInt((a.sectionName.match(/\d+/) || ['0'])[0], 10);
        const numB = parseInt((b.sectionName.match(/\d+/) || ['0'])[0], 10);
        if (numA !== numB) return numA - numB;

        // Tertiary: row ascending (A < B < C ...)
        if (a.row !== b.row) return a.row.localeCompare(b.row);

        // Quaternary: seat number ascending
        return a.seatNumber - b.seatNumber;
    });
}

/**
 * Sort seats by distance from stage (closest first)
 * @param {Array} seats - Array of seat objects
 * @returns {Array} - Sorted array
 */
function sortSeatsByDistance(seats) {
    const stage = mapState.stage;
    const stageCenterX = stage.x + stage.width / 2;
    const stageCenterY = stage.y + stage.height / 2;

    return [...seats].sort((a, b) => {
        const distA = Math.sqrt(
            Math.pow(a.x - stageCenterX, 2) +
            Math.pow(a.y - stageCenterY, 2)
        );
        const distB = Math.sqrt(
            Math.pow(b.x - stageCenterX, 2) +
            Math.pow(b.y - stageCenterY, 2)
        );
        return distA - distB;
    });
}
