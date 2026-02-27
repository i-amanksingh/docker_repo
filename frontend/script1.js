let active_update = null;
let open_order_update = null;

function hideall() {
  stopActiveUpdates();
  stopOpenOrderUpdates();
  document.querySelectorAll(
    "#home-page, #analyze-trades-page, #Active_trades_data, #place-trade-page"
  ).forEach(el => {
    el.classList.add("hidden");
  });
}

function Analyze_trades(){
    hideall();
    document.getElementById("analyze-trades-page").classList.remove("hidden");
    loadAnalysis();
}

function startActiveUpdates() {
  if (active_update) return;

  const poll = async () => {
    await updateActiveTrades();
    active_update = setTimeout(poll, 1000);
  };
  poll();
}

function stopActiveUpdates() {
  clearTimeout(active_update);
  active_update = null;
}

function Active_trades(){
    hideall();
    document.getElementById("Active_trades_data").classList.remove("hidden");
    startActiveTrades();
    startClosedTrades();
    startActiveUpdates();
}

async function updateActiveTrades() {
  try {
    const response = await fetchData('/api/get-active-trades', 'GET');
    const activeSymbols = response.success ? response.data.map(t => t.symbol) : [];

    // Remove trades no longer active
    document.querySelectorAll('#active-trades-list .trade-item').forEach(item => {
      if (!activeSymbols.includes(item.dataset.symbol)) {
        item.remove();
      }
    });

    if (!response.success) return;

    response.data.forEach(trade => {

      const tradeItem = document.querySelector(
        `#active-trades-list .trade-item[data-symbol="${trade.symbol}"]`
      );

      if (!tradeItem) return;

      // Update current price
      const currentPriceEl = tradeItem.querySelector(".trade-current-price");
      if (currentPriceEl) currentPriceEl.textContent = trade.current_price;

      // Update amount
      const sizeEl = tradeItem.querySelector(".trade-size");
      if (sizeEl) sizeEl.textContent = trade.position_size;

      // Update P&L
      const pctEl = tradeItem.querySelector(".trade-pct");
      pctEl.textContent = trade.profit_pct;
      const pctValue = parseFloat(trade.profit_pct);
      pctEl.classList.toggle("profit", pctValue >= 0);
      pctEl.classList.toggle("loss", pctValue < 0);
    });

  } catch (err) {
    console.error("Live update failed:", err);
  }
}

function edit_trade(button) {
    // TODO: implement edit trade functionality
}

function close_trade(button) {
    const tradeItem = button.closest('.trade-item');
    const symbol = tradeItem.dataset.symbol;
    
    document.getElementById('popup-symbol').value = symbol;
    document.getElementById('popup-order-type').value = 'market';
    document.getElementById('popup-sell-price').value = '';
    document.getElementById('popup-sell-price').classList.add('hidden');
    document.getElementById('pop-up').classList.remove('hidden');
}

function closePopup() {
    document.getElementById('pop-up').classList.add('hidden');
}

function toggleSellPrice() {
    const orderType = document.getElementById('popup-order-type').value;
    const sellPriceInput = document.getElementById('popup-sell-price');
    
    if (orderType === 'limit') {
        sellPriceInput.classList.remove('hidden');
    } else {
        sellPriceInput.classList.add('hidden');
        sellPriceInput.value = '';
    }
}

function toggleBuyPrice() {
    const orderType = document.getElementById('place-order-type').value;
    const buyPriceInput = document.getElementById('place-buy-price');
    
    if (orderType === 'limit') {
        buyPriceInput.classList.remove('hidden');
    } else {
        buyPriceInput.classList.add('hidden');
        buyPriceInput.value = '';
    }
}

async function submitCloseTrade() {
    const symbol = document.getElementById('popup-symbol').value;
    const orderType = document.getElementById('popup-order-type').value;
    const sellPrice = document.getElementById('popup-sell-price').value;
    
    if (orderType === 'limit' && !sellPrice) {
        alert('Please enter sell price for limit order');
        return;
    }
    
    const data = {
        symbol: symbol,
        orderType: orderType,
        sellPrice: orderType === 'limit' ? sellPrice : null
    };
    
    let response = await fetchData('/api/close-trade', 'POST', JSON.stringify(data));
    if (!response.success) {
        alert(response.error || 'Failed to close trade');
        return;
    }
    console.log('Closing trade:', data);

    closePopup();
    startActiveTrades();
    startClosedTrades();
    alert(`Trade ${symbol} closed with ${orderType} order`);
}

async function startActiveTrades() {
    const activeTradesList = document.getElementById("active-trades-list");
    activeTradesList.innerHTML = '';
    
    try {
        let response = await fetchData('/api/get-active-trades', 'GET');
        if (!response.success) return;

        response.data.forEach(trade => {
          const createElement = document.createElement('div');
          createElement.className = 'trade-item';
          createElement.dataset.symbol = trade.symbol;
          const pctValue = parseFloat(trade.profit_pct);
          const pctClass = pctValue >= 0 ? 'profit' : 'loss';
          const isFuture = trade.trade_mode === 'future';
          const modeBadge = isFuture
            ? `<span class="trade-badge future-${trade.position_side}">${trade.position_side.toUpperCase()} ${trade.leverage}x</span>`
            : `<span class="trade-badge spot-badge">SPOT</span>`;
          let extraRows = '';
          if (isFuture) {
            extraRows = `
                      <div class="trade-info-row">
                        <span class="trade-label">Margin</span>
                        <span class="trade-value">${trade.position_size}</span>
                      </div>
                      <div class="trade-info-row">
                        <span class="trade-label">Effective</span>
                        <span class="trade-value trade-size">${trade.effective_capital}</span>
                      </div>
                      <div class="trade-info-row">
                        <span class="trade-label">Liq. Price</span>
                        <span class="trade-value trade-liq">${trade.liq_price || '-'}</span>
                      </div>`;
          } else {
            extraRows = `
                      <div class="trade-info-row">
                        <span class="trade-label">Amount</span>
                        <span class="trade-value trade-size">${trade.position_size}</span>
                      </div>`;
          }
          createElement.innerHTML =               
                      `<div class="trade-header">
                      <div class="trade-header-left">
                        <span class="trade-symbol">${trade.symbol}</span>
                        ${modeBadge}
                      </div>
                      <span class="trade-pct ${pctClass}">${trade.profit_pct}</span>
                    </div>
                    <div class="trade-info">
                      <div class="trade-info-row">
                        <span class="trade-label">Live Price</span>
                        <span class="trade-value trade-current-price">${trade.current_price}</span>
                      </div>
                      ${extraRows}
                      <div class="trade-info-row">
                        <span class="trade-label">Entry</span>
                        <span class="trade-value">${trade.buy_price}</span>
                      </div>
                    </div>
                    <div class="trade-actions">
                      <button class="edit-trade-btn" onclick="edit_trade(this)">
                        Edit Trade
                      </button>
                      <button class="close-trade-btn" onclick="close_trade(this)">
                        Close Trade
                      </button>
                    </div>`;

          activeTradesList.appendChild(createElement);
        });
    } catch (err) {
        console.error("Failed to load active trades:", err);
    }
}

async function startClosedTrades() {
    const closedTradesList = document.getElementById("closed-trades-list");
    closedTradesList.innerHTML = '';
    
    try {
        let response = await fetchData('/api/get-closed-trades', 'GET');
        if (!response.success) return;

        response.data.forEach(trade => {  
            const createElement = document.createElement('div');
            createElement.className = 'trade-item closed';
            createElement.dataset.symbol = trade.symbol;
            const pctValue = parseFloat(trade.profit_pct);
            const pctClass = pctValue >= 0 ? 'profit' : 'loss';
            const isFuture = trade.trade_mode === 'future';
            const modeBadge = isFuture
              ? `<span class="trade-badge future-${trade.position_side}">${trade.position_side.toUpperCase()} ${trade.leverage}x</span>`
              : `<span class="trade-badge spot-badge">SPOT</span>`;
            createElement.innerHTML =               
                        `<div class="trade-header">
                        <div class="trade-header-left">
                          <span class="trade-symbol">${trade.symbol}</span>
                          ${modeBadge}
                        </div>
                        <span class="trade-pct ${pctClass}">${trade.profit_pct}</span>
                      </div>
                      <div class="trade-info">
                        <div class="trade-info-row">
                          <span class="trade-label">Buy</span>
                          <span class="trade-value">${trade.buy_price}</span>
                        </div>
                        <div class="trade-info-row">
                          <span class="trade-label">Sell</span>
                          <span class="trade-value">${trade.sell_price}</span>
                        </div>
                        <div class="trade-info-row">
                          <span class="trade-label">Closed</span>
                          <span class="trade-value" style="font-size:12px">${trade.timestamp}</span>
                        </div>
                      </div>`;

            closedTradesList.appendChild(createElement);
        });
    } catch (err) {
        console.error("Failed to load closed trades:", err);
    }
}

function Place_trade(){
    hideall();
    document.getElementById("place-trade-page").classList.remove("hidden");
    loadOpenOrders();
    startOpenOrderUpdates();
}

function goHome(){
    hideall();
    document.getElementById("home-page").classList.remove("hidden");
}

// Live Trades page tab switching
function showTab(tab) {
    document.querySelectorAll('#trade-tabs .tab-btn').forEach(btn => btn.classList.remove('active'));
    document.querySelector(`#trade-tabs [data-tab="${tab}"]`).classList.add('active');
    
    document.getElementById('active-trades-section').classList.toggle('hidden', tab !== 'active');
    document.getElementById('closed-trades-section').classList.toggle('hidden', tab !== 'closed');
}

function showPlaceTab(tab) {
    document.querySelectorAll('#place-trade-tabs .tab-btn').forEach(btn => btn.classList.remove('active'));
    document.querySelector(`#place-trade-tabs [data-tab="${tab}"]`).classList.add('active');
    
    document.getElementById('place-trade-section').classList.toggle('hidden', tab !== 'place');
    document.getElementById('close-trade-section').classList.toggle('hidden', tab !== 'close');
}

// ===== Spot / Future mode switching =====
function showTradeMode(mode) {
    document.querySelectorAll('#trade-mode-tabs .mode-tab').forEach(btn => btn.classList.remove('active'));
    document.querySelector(`#trade-mode-tabs [data-mode="${mode}"]`).classList.add('active');

    document.getElementById('spot-trade-form').classList.toggle('hidden', mode !== 'spot');
    document.getElementById('future-trade-form').classList.toggle('hidden', mode !== 'future');

    // Reset futures form when switching
    if (mode === 'future') {
        resetFuturesForm();
    }
}

let futuresPositionSide = 'long';

function selectPositionSide(side) {
    futuresPositionSide = side;
    document.querySelectorAll('#position-side-tabs .position-tab').forEach(btn => btn.classList.remove('active'));
    document.querySelector(`#position-side-tabs [data-side="${side}"]`).classList.add('active');
    // Recalculate TP/SL since direction flips for long vs short
    recalcFutureTpSl();
}

function resetFuturesForm() {
    document.getElementById('future-step-2').classList.add('hidden');
    document.getElementById('future-symbol-status').textContent = '';
    document.getElementById('future-symbol-status').className = 'symbol-status';

    // Reset symbol input to original state
    const symbolInput = document.getElementById('future-symbol');
    symbolInput.value = '';
    symbolInput.readOnly = false;
    symbolInput.style.background = '';
    symbolInput.style.color = '';

    // Reset check button to original state
    const checkBtn = document.getElementById('future-check-btn');
    checkBtn.innerHTML = '➤';
    checkBtn.style.background = '';
    checkBtn.style.borderColor = '';
    checkBtn.onclick = checkFuturesSymbol;

    document.getElementById('future-leverage').value = 10;
    document.getElementById('future-leverage-input').value = 10;
    document.getElementById('future-amount').value = '';
    document.getElementById('future-order-type').value = 'market';
    document.getElementById('future-buy-price').value = '';
    document.getElementById('future-buy-price').classList.add('hidden');
    document.getElementById('future-tp').value = '';
    document.getElementById('future-sl').value = '';
    // Reset future TP/SL sliders
    document.getElementById('future-tp-slider').value = 0;
    document.getElementById('future-sl-slider').value = 0;
    document.getElementById('future-tp-slider-pct').textContent = '0%';
    document.getElementById('future-sl-slider-pct').textContent = '0%';
    cachedFuturePrice = null;
    cachedFutureSymbol = '';
    futuresPositionSide = 'long';
    selectPositionSide('long');
}

// ===== Futures: Check Symbol =====
async function checkFuturesSymbol() {
    const symbolInput = document.getElementById('future-symbol');
    const statusEl = document.getElementById('future-symbol-status');
    const checkBtn = document.getElementById('future-check-btn');
    const step2 = document.getElementById('future-step-2');
    const symbol = symbolInput.value.trim().toUpperCase();

    if (!symbol) {
        statusEl.textContent = 'Enter a symbol name';
        statusEl.className = 'symbol-status error';
        return;
    }

    // Loading state
    checkBtn.classList.add('loading');
    checkBtn.innerHTML = '⏳';
    statusEl.textContent = '⏳ Checking...';
    statusEl.className = 'symbol-status';

    try {
        const response = await fetchData(`/api/check-futures-symbol?symbol=${symbol}`, 'GET');

        if (response.success) {
            const maxLeverage = response.max_leverage || 200;
            statusEl.textContent = `✓ ${symbol} available — Max leverage: ${maxLeverage}x`;
            statusEl.className = 'symbol-status success';

            // Configure leverage slider with max from API
            const slider = document.getElementById('future-leverage');
            const leverageInput = document.getElementById('future-leverage-input');
            slider.max = maxLeverage;
            leverageInput.max = maxLeverage;
            slider.value = Math.min(10, maxLeverage);
            leverageInput.value = Math.min(10, maxLeverage);

            // Show step 2
            step2.classList.remove('hidden');

            // Lock symbol input after verification
            symbolInput.readOnly = true;
            symbolInput.style.background = 'rgba(255,255,255,0.2)';
            symbolInput.style.color = '#b8ff4a';
            checkBtn.innerHTML = '✓';
            checkBtn.style.background = 'rgba(78, 255, 78, 0.2)';
            checkBtn.style.borderColor = 'rgba(78, 255, 78, 0.5)';
            checkBtn.onclick = () => {
                // Allow re-check: reset everything
                symbolInput.readOnly = false;
                symbolInput.style.background = '';
                symbolInput.style.color = '';
                checkBtn.innerHTML = '➤';
                checkBtn.style.background = '';
                checkBtn.style.borderColor = '';
                checkBtn.onclick = checkFuturesSymbol;
                step2.classList.add('hidden');
                statusEl.textContent = '';
                statusEl.className = 'symbol-status';
            };
        } else {
            statusEl.textContent = response.error || 'Symbol not found';
            statusEl.className = 'symbol-status error';
            step2.classList.add('hidden');
        }
    } catch (err) {
        statusEl.textContent = 'Network error, try again';
        statusEl.className = 'symbol-status error';
        step2.classList.add('hidden');
    }

    checkBtn.classList.remove('loading');
}

// ===== Leverage Slider/Input Sync =====
function updateLeverageValue() {
    const slider = document.getElementById('future-leverage');
    document.getElementById('future-leverage-input').value = slider.value;
    // Recalculate TP/SL with new leverage
    recalcFutureTpSl();
}

function updateLeverageSlider() {
    const input = document.getElementById('future-leverage-input');
    const slider = document.getElementById('future-leverage');
    let val = parseInt(input.value) || 1;
    val = Math.max(1, Math.min(parseInt(slider.max), val));
    input.value = val;
    slider.value = val;
    // Recalculate TP/SL with new leverage
    recalcFutureTpSl();
}

function recalcFutureTpSl() {
    const tpSlider = parseFloat(document.getElementById('future-tp-slider').value);
    const slSlider = parseFloat(document.getElementById('future-sl-slider').value);
    if (tpSlider > 0) updateFutureTpValue();
    if (slSlider > 0) updateFutureSlValue();
}

function toggleFutureBuyPrice() {
    const orderType = document.getElementById('future-order-type').value;
    const buyPriceInput = document.getElementById('future-buy-price');
    if (orderType === 'limit') {
        buyPriceInput.classList.remove('hidden');
    } else {
        buyPriceInput.classList.add('hidden');
        buyPriceInput.value = '';
    }
}

// ===== Submit Futures Trade =====
async function submitFuturesTrade() {
    const symbol = document.getElementById('future-symbol').value.trim().toUpperCase();
    const leverage = parseInt(document.getElementById('future-leverage').value);
    const amount = document.getElementById('future-amount').value.trim();
    const orderType = document.getElementById('future-order-type').value;
    const buyPrice = document.getElementById('future-buy-price').value.trim();
    const tp = document.getElementById('future-tp').value.trim();
    const sl = document.getElementById('future-sl').value.trim();

    if (!symbol || !amount || !tp || !sl) {
        alert('Please fill all required fields');
        return;
    }
    if (isNaN(parseFloat(amount)) || parseFloat(amount) <= 0) {
        alert('Amount must be a valid number');
        return;
    }
    if (isNaN(parseFloat(tp)) || parseFloat(tp) <= 0) {
        alert('TP must be a valid number');
        return;
    }
    if (isNaN(parseFloat(sl)) || parseFloat(sl) <= 0) {
        alert('SL must be a valid number');
        return;
    }
    if (orderType === 'limit' && !buyPrice) {
        alert('Please enter buy price for limit order');
        return;
    }

    // For market orders, recalculate TP/SL from slider % using fresh live price
    // so values match the actual entry price (avoids stale-cache race condition)
    let finalTp = tp;
    let finalSl = sl;
    if (orderType === 'market') {
        const tpSliderVal = parseFloat(document.getElementById('future-tp-slider').value);
        const slSliderVal = parseFloat(document.getElementById('future-sl-slider').value);
        if (tpSliderVal > 0 || slSliderVal > 0) {
            // Fetch fresh price
            cachedFuturePrice = null;
            cachedFutureSymbol = '';
            try {
                const freshRes = await fetchData(`/api/get-price?symbol=${symbol}`, 'GET');
                if (freshRes.success) {
                    const freshPrice = parseFloat(freshRes.price);
                    if (tpSliderVal > 0) {
                        const tpMove = tpSliderVal / leverage;
                        finalTp = futuresPositionSide === 'long'
                            ? freshPrice * (1 + tpMove / 100)
                            : freshPrice * (1 - tpMove / 100);
                        finalTp = smartRound(finalTp, freshPrice);
                    }
                    if (slSliderVal > 0) {
                        const slMove = slSliderVal / leverage;
                        finalSl = futuresPositionSide === 'long'
                            ? freshPrice * (1 - slMove / 100)
                            : freshPrice * (1 + slMove / 100);
                        finalSl = smartRound(finalSl, freshPrice);
                    }
                }
            } catch (e) {
                console.error('Failed to refresh price for TP/SL recalc:', e);
            }
        }
    }

    const data = {
        symbol,
        orderType,
        tradeMode: 'future',
        leverage,
        positionSide: futuresPositionSide,
        buy_price: orderType === 'limit' ? buyPrice : null,
        amount,
        tp: finalTp,
        sl: finalSl
    };

    const response = await fetchData('/api/future/place-trade', 'POST', JSON.stringify(data));
    if (!response.success) {
        alert(response.error || 'Failed to place futures trade');
        return;
    }

    alert('Futures trade placed successfully');
    resetFuturesForm();
    showTradeMode('future');
    loadOpenOrders();
}

// ===== TP/SL Slider Logic =====
let cachedSpotPrice = null;
let cachedSpotSymbol = '';
let cachedFuturePrice = null;
let cachedFutureSymbol = '';

async function getSpotBasePrice() {
    const symbol = document.getElementById('place-symbol').value.trim().toUpperCase();
    if (!symbol) return null;

    // If limit order, use the buy price entered
    const orderType = document.getElementById('place-order-type').value;
    if (orderType === 'limit') {
        const bp = parseFloat(document.getElementById('place-buy-price').value);
        if (!isNaN(bp) && bp > 0) return bp;
    }

    // For market orders, fetch current price (cached per symbol)
    if (symbol === cachedSpotSymbol && cachedSpotPrice !== null) {
        return cachedSpotPrice;
    }
    try {
        const res = await fetchData(`/api/get-price?symbol=${symbol}`, 'GET');
        if (res.success) {
            cachedSpotPrice = parseFloat(res.price);
            cachedSpotSymbol = symbol;
            return cachedSpotPrice;
        }
    } catch (e) {
        console.error('Failed to fetch spot price:', e);
    }
    return null;
}

async function getFutureBasePrice() {
    const symbol = document.getElementById('future-symbol').value.trim().toUpperCase();
    if (!symbol) return null;

    const orderType = document.getElementById('future-order-type').value;
    if (orderType === 'limit') {
        const bp = parseFloat(document.getElementById('future-buy-price').value);
        if (!isNaN(bp) && bp > 0) return bp;
    }

    if (symbol === cachedFutureSymbol && cachedFuturePrice !== null) {
        return cachedFuturePrice;
    }
    try {
        const res = await fetchData(`/api/get-price?symbol=${symbol}`, 'GET');
        if (res.success) {
            cachedFuturePrice = parseFloat(res.price);
            cachedFutureSymbol = symbol;
            return cachedFuturePrice;
        }
    } catch (e) {
        console.error('Failed to fetch future price:', e);
    }
    return null;
}

function smartRound(price, basePrice) {
    if (basePrice >= 1000) return price.toFixed(2);
    if (basePrice >= 1) return price.toFixed(4);
    if (basePrice >= 0.01) return price.toFixed(6);
    return price.toFixed(8);
}

async function updateTpValue() {
    const slider = document.getElementById('tp-slider');
    const pctLabel = document.getElementById('tp-slider-pct');
    const pct = parseFloat(slider.value);
    pctLabel.textContent = pct + '%';

    if (pct === 0) {
        document.getElementById('place-tp').value = '';
        return;
    }

    const basePrice = await getSpotBasePrice();
    if (!basePrice) return;

    const tp = basePrice * (1 + pct / 100);
    document.getElementById('place-tp').value = smartRound(tp, basePrice);
}

async function updateSlValue() {
    const slider = document.getElementById('sl-slider');
    const pctLabel = document.getElementById('sl-slider-pct');
    const pct = parseFloat(slider.value);
    pctLabel.textContent = pct + '%';

    if (pct === 0) {
        document.getElementById('place-sl').value = '';
        return;
    }

    const basePrice = await getSpotBasePrice();
    if (!basePrice) return;

    const sl = basePrice * (1 - pct / 100);
    document.getElementById('place-sl').value = smartRound(sl, basePrice);
}

async function updateFutureTpValue() {
    const slider = document.getElementById('future-tp-slider');
    const pctLabel = document.getElementById('future-tp-slider-pct');
    const pct = parseFloat(slider.value);
    pctLabel.textContent = pct + '%';

    if (pct === 0) {
        document.getElementById('future-tp').value = '';
        return;
    }

    const basePrice = await getFutureBasePrice();
    if (!basePrice) return;

    const leverage = parseInt(document.getElementById('future-leverage').value) || 1;
    // Slider % = desired P&L %. Actual price move needed = pct / leverage.
    const priceMovePct = pct / leverage;
    const side = futuresPositionSide;
    let tp;
    if (side === 'long') {
        tp = basePrice * (1 + priceMovePct / 100);
    } else {
        tp = basePrice * (1 - priceMovePct / 100);
    }
    document.getElementById('future-tp').value = smartRound(tp, basePrice);
}

async function updateFutureSlValue() {
    const slider = document.getElementById('future-sl-slider');
    const pctLabel = document.getElementById('future-sl-slider-pct');
    const pct = parseFloat(slider.value);
    pctLabel.textContent = pct + '%';

    if (pct === 0) {
        document.getElementById('future-sl').value = '';
        return;
    }

    const basePrice = await getFutureBasePrice();
    if (!basePrice) return;

    const leverage = parseInt(document.getElementById('future-leverage').value) || 1;
    // Slider % = desired P&L %. Actual price move needed = pct / leverage.
    const priceMovePct = pct / leverage;
    const side = futuresPositionSide;
    let sl;
    if (side === 'long') {
        sl = basePrice * (1 - priceMovePct / 100);
    } else {
        sl = basePrice * (1 + priceMovePct / 100);
    }
    document.getElementById('future-sl').value = smartRound(sl, basePrice);
}

// Invalidate cached price when symbol changes
document.addEventListener('DOMContentLoaded', () => {
    const spotSymbol = document.getElementById('place-symbol');
    if (spotSymbol) {
        spotSymbol.addEventListener('input', () => {
            cachedSpotPrice = null;
            cachedSpotSymbol = '';
        });
    }
    const futureSymbol = document.getElementById('future-symbol');
    if (futureSymbol) {
        futureSymbol.addEventListener('input', () => {
            cachedFuturePrice = null;
            cachedFutureSymbol = '';
        });
    }

    // Also invalidate when order type or buy price changes (for limit orders)
    const spotOrderType = document.getElementById('place-order-type');
    if (spotOrderType) spotOrderType.addEventListener('change', () => { cachedSpotPrice = null; cachedSpotSymbol = ''; });
    const spotBuyPrice = document.getElementById('place-buy-price');
    if (spotBuyPrice) spotBuyPrice.addEventListener('input', () => { cachedSpotPrice = null; cachedSpotSymbol = ''; });
    const futureOrderType = document.getElementById('future-order-type');
    if (futureOrderType) futureOrderType.addEventListener('change', () => { cachedFuturePrice = null; cachedFutureSymbol = ''; });
    const futureBuyPrice = document.getElementById('future-buy-price');
    if (futureBuyPrice) futureBuyPrice.addEventListener('input', () => { cachedFuturePrice = null; cachedFutureSymbol = ''; });
});

async function submitPlaceTrade(){
    const symbol = document.getElementById("place-symbol").value.trim();
    const orderType = document.getElementById("place-order-type").value;
    const buy_price = document.getElementById("place-buy-price").value.trim();
    const amount = document.getElementById("place-amount").value.trim();
    const tp = document.getElementById("place-tp").value.trim();
    const sl = document.getElementById("place-sl").value.trim();

    if (!symbol || !amount || !tp || !sl) {
        alert('Please fill all fields');
        return;
    }

    if (isNaN(parseFloat(amount)) || parseFloat(amount) <= 0) {
        alert('Amount must be a valid number');
        return;
    }
    if (isNaN(parseFloat(tp)) || parseFloat(tp) <= 0) {
        alert('TP must be a valid number');
        return;
    }
    if (isNaN(parseFloat(sl)) || parseFloat(sl) <= 0) {
        alert('SL must be a valid number');
        return;
    }

    if (orderType === 'limit' && !buy_price) {
        alert('Please enter buy price for limit order');
        return;
    }

    // For market orders, recalculate TP/SL from slider % using fresh live price
    let finalTp = tp;
    let finalSl = sl;
    if (orderType !== 'limit') {
        const tpSliderVal = parseFloat(document.getElementById('tp-slider').value);
        const slSliderVal = parseFloat(document.getElementById('sl-slider').value);
        if (tpSliderVal > 0 || slSliderVal > 0) {
            cachedSpotPrice = null;
            cachedSpotSymbol = '';
            try {
                const freshRes = await fetchData(`/api/get-price?symbol=${symbol.toUpperCase()}`, 'GET');
                if (freshRes.success) {
                    const freshPrice = parseFloat(freshRes.price);
                    if (tpSliderVal > 0) {
                        finalTp = smartRound(freshPrice * (1 + tpSliderVal / 100), freshPrice);
                    }
                    if (slSliderVal > 0) {
                        finalSl = smartRound(freshPrice * (1 - slSliderVal / 100), freshPrice);
                    }
                }
            } catch (e) {
                console.error('Failed to refresh price for TP/SL recalc:', e);
            }
        }
    }

    const data = {
        symbol: symbol.toUpperCase(),
        orderType,
        buy_price: orderType === 'limit' ? buy_price : null,
        amount,
        tp: finalTp,
        sl: finalSl
    };

    let response = await fetchData('/api/place-trade', 'POST', JSON.stringify(data));
    if (!response.success) {
        alert(response.error || 'Failed to place trade');
        return;
    }
    
    alert('Trade placed successfully');
     document.getElementById('place-symbol').value = '';
     document.getElementById('place-order-type').value = 'market';
     document.getElementById('place-buy-price').value = '';
     document.getElementById('place-buy-price').classList.add('hidden');
     document.getElementById('place-amount').value = '';
     document.getElementById('place-tp').value = '';
     document.getElementById('place-sl').value = '';
     // Reset spot TP/SL sliders
     document.getElementById('tp-slider').value = 0;
     document.getElementById('sl-slider').value = 0;
     document.getElementById('tp-slider-pct').textContent = '0%';
     document.getElementById('sl-slider-pct').textContent = '0%';
     cachedSpotPrice = null;
     cachedSpotSymbol = '';
     loadOpenOrders();
}

function goToActiveTrades() {
    hideall();
    document.getElementById("Active_trades_data").classList.remove("hidden");
}

// --- Open Orders ---
function startOpenOrderUpdates() {
    if (open_order_update) return;
    const poll = async () => {
        await loadOpenOrders();
        open_order_update = setTimeout(poll, 5000);
    };
    poll();
}

function stopOpenOrderUpdates() {
    clearTimeout(open_order_update);
    open_order_update = null;
}

let editingOrderId = null;

async function loadOpenOrders() {
    const list = document.getElementById('open-orders-list');
    if (!list) return;
    try {
        const response = await fetchData('/api/get-open-orders', 'GET');
        if (!response.success) {
            list.innerHTML = '<p style="text-align:center;color:#aaa;font-size:13px;">No open orders</p>';
            return;
        }
        list.innerHTML = '';
        response.data.forEach(order => {
            const el = document.createElement('div');
            el.className = 'trade-item open-order-card';
            el.dataset.orderId = order.order_id;

            const isFuture = order.trade_mode === 'future';
            const side = (order.position_side || 'long').toUpperCase();
            const modeBadge = isFuture
                ? `<span class="trade-badge future-${order.position_side}">${side} ${order.leverage}x</span>`
                : `<span class="trade-badge spot-badge">SPOT</span>`;

            const isCloseOrder = order.order_type === 'close';
            const typeBadge = isCloseOrder
                ? `<span class="trade-badge close-badge">CLOSE</span>`
                : `<span class="trade-badge open-badge">LIMIT BUY</span>`;

            const priceLabel = isCloseOrder ? 'Sell Target' : 'Limit Price';

            let detailRows = `
                    <div class="trade-info-row">
                        <span class="trade-label">${priceLabel}</span>
                        <span class="trade-value">${order.buy_price}</span>
                    </div>
                    <div class="trade-info-row">
                        <span class="trade-label">Market Price</span>
                        <span class="trade-value">${order.current_price}</span>
                    </div>`;

            if (!isCloseOrder) {
                const tpStr = typeof order.tp === 'number' ? `$${order.tp.toFixed(6)}` : order.tp;
                const slStr = typeof order.sl === 'number' ? `$${order.sl.toFixed(6)}` : order.sl;
                const amtStr = typeof order.amount === 'number' ? `$${order.amount.toFixed(2)}` : order.amount;
                detailRows += `
                    <div class="trade-info-row">
                        <span class="trade-label">Amount</span>
                        <span class="trade-value">${amtStr}</span>
                    </div>
                    <div class="trade-info-row">
                        <span class="trade-label">Take Profit</span>
                        <span class="trade-value" style="color:#4eff4e">${tpStr}</span>
                    </div>
                    <div class="trade-info-row">
                        <span class="trade-label">Stop Loss</span>
                        <span class="trade-value" style="color:#ff4e4e">${slStr}</span>
                    </div>`;
            }

            detailRows += `
                    <div class="trade-info-row">
                        <span class="trade-label">Placed</span>
                        <span class="trade-value" style="font-size:11px;opacity:0.7">${order.timestamp}</span>
                    </div>`;

            const editBtn = isCloseOrder ? '' : `<button class="edit-trade-btn" onclick="editOpenOrder(${order.order_id})">✏️ Edit</button>`;

            el.innerHTML = `
                <div class="trade-header">
                    <div class="trade-header-left">
                        <span class="trade-symbol">${order.symbol}</span>
                        ${modeBadge}
                        ${typeBadge}
                    </div>
                    <span class="order-status-label">⏳ Pending</span>
                </div>
                <div class="trade-info">
                    ${detailRows}
                </div>
                <div class="trade-actions">
                    ${editBtn}
                    <button class="close-trade-btn" onclick="cancelOpenOrder(${order.order_id})">✖ Cancel</button>
                </div>`;
            list.appendChild(el);
        });
    } catch (err) {
        console.error('Failed to load open orders:', err);
    }
}

function editOpenOrder(orderId) {
    // Find the card to pre-fill values
    const card = document.querySelector(`.open-order-card[data-order-id="${orderId}"]`);
    if (!card) return;

    editingOrderId = orderId;
    const rows = card.querySelectorAll('.trade-info-row');
    // rows: 0=LimitPrice, 1=MarketPrice, 2=Amount, 3=TP, 4=SL, 5=Placed
    const limitText = rows[0]?.querySelector('.trade-value')?.textContent?.replace('$','') || '';
    const tpText = rows[3]?.querySelector('.trade-value')?.textContent?.replace('$','') || '';
    const slText = rows[4]?.querySelector('.trade-value')?.textContent?.replace('$','') || '';
    const symbol = card.querySelector('.trade-symbol')?.textContent || '';

    document.getElementById('edit-order-info').textContent = `Editing: ${symbol}`;
    document.getElementById('edit-order-bp').value = limitText;
    document.getElementById('edit-order-tp').value = tpText;
    document.getElementById('edit-order-sl').value = slText;
    document.getElementById('edit-order-modal').classList.remove('hidden');
}

async function saveEditOrder() {
    if (!editingOrderId) return;
    const bp = document.getElementById('edit-order-bp').value.trim();
    const tp = document.getElementById('edit-order-tp').value.trim();
    const sl = document.getElementById('edit-order-sl').value.trim();

    const body = {};
    if (bp) body.buy_price = bp;
    if (tp) body.tp = tp;
    if (sl) body.sl = sl;

    const res = await fetchData(`/api/edit-open-order/${editingOrderId}`, 'PUT', JSON.stringify(body));
    if (!res.success) {
        alert(res.error || 'Failed to edit order');
        return;
    }
    alert('Order updated');
    closeEditOrderModal();
    loadOpenOrders();
}

function closeEditOrderModal() {
    editingOrderId = null;
    document.getElementById('edit-order-modal').classList.add('hidden');
}

async function cancelOpenOrder(orderId) {
    const response = await fetchData(`/api/cancel-open-order/${orderId}`, 'DELETE');
    if (!response.success) {
        alert(response.error || 'Failed to cancel order');
        return;
    }
    alert('Order cancelled');
    loadOpenOrders();
}

async function fetchData(endpoint, method, body = null) {
  const options = {
    method: method.toUpperCase(),
    headers: {
      "Content-Type": "application/json"
    },
    body
  };

  const response = await fetch(endpoint, options);
  const result = await response.json();

  if (!response.ok) {
    return {
      success: false,
      error: result.error || "Request failed"
    };
  }

  return result;
}

async function delete_analysis(e){
    const item = e.target.closest('.analysis-item');
    const analysisId = item.dataset.analysisId;

    const response = await fetchData(`/api/delete-analysis/${analysisId}`, 'DELETE');
    if (!response.success) {
        alert(response.error || 'Failed to delete analysis');
        return;
    }
    alert('Analysis deleted successfully');
    item.remove();
}

async function edit_analysis(e){
    const item = e.target.closest('.analysis-item');
    const analysisId = item.dataset.analysisId;
    const symbol = item.querySelector('.symbol-name').textContent;
    const resistance = item.querySelector('.resistance-level').textContent.replace('$', '');
    const tp = item.querySelector('.tp-value').textContent.replace('$', '');
    const sl = item.querySelector('.sl-value').textContent.replace('$', '');
    
    // Delete the old analysis from backend first
    const response = await fetchData(`/api/delete-analysis/${analysisId}`, 'DELETE');
    if (!response.success) {
        alert(response.error || 'Failed to delete old analysis');
        return;
    }
    
    // Fill form with old values for editing
    document.getElementById('symbol').value = symbol;
    document.getElementById('resistance').value = resistance;
    document.getElementById('tp').value = tp;
    document.getElementById('sl').value = sl;
    
    item.remove();
}

async function submitForm(){
    let endpoint = '/api/submit-analysis';
    const list = document.getElementById("analysis-list");
    const symbol = document.getElementById("symbol").value.trim();
    const resistance = document.getElementById("resistance").value.trim();
    const tp = document.getElementById("tp").value.trim();
    const sl = document.getElementById("sl").value.trim();
    
    if (!symbol || !resistance || !tp || !sl) {
        alert('Please fill all fields');
        return;
    }
    let data = {symbol, resistance, tp, sl};
    let response = await fetchData(endpoint, 'POST', JSON.stringify(data));
    if (response.success) {
        alert('Analysis submitted successfully');
        loadAnalysis();
      // Clear inputs
      document.getElementById('symbol').value = '';
      document.getElementById('resistance').value = '';
      document.getElementById('tp').value = '';
      document.getElementById('sl').value = '';
  }
  else{
      let error = response.error || 'Failed to submit analysis';
      alert(error);
  }
}

async function loadAnalysis(){
  let analysisList = document.getElementById("analysis-list");
  analysisList.innerHTML = '';
  let response = await fetchData('/api/get-analysis', 'GET');
  if (!response.success) return;

  response.data.forEach(item => {    
    const el = document.createElement("div");
    el.className = "analysis-item";
    el.dataset.analysisId = item.analysis_id;

    el.innerHTML = `
      <div class="analysis-data">
        <span class="symbol-name">${item.symbol}</span>
        <span class="resistance-level">$${item.resistance}</span>
        <span class="tp-value">$${item.tp}</span>
        <span class="sl-value">$${item.sl}</span>
      </div>
      <div class="analysis-actions">
        <button class="edit-btn" onclick="edit_analysis(event)">✏️</button>
        <button class="delete-btn" onclick="delete_analysis(event)">🗑️</button>
      </div>
    `;

    analysisList.appendChild(el);})
}