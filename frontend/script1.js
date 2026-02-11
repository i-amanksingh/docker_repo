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
          createElement.innerHTML =               
                      `<div class="trade-header">
                      <span class="trade-symbol">${trade.symbol}</span>
                      <span class="trade-pct ${pctClass}">${trade.profit_pct}</span>
                    </div>
                    <div class="trade-info">
                      <div class="trade-info-row">
                        <span class="trade-label">Live Price</span>
                        <span class="trade-value trade-current-price">${trade.current_price}</span>
                      </div>
                      <div class="trade-info-row">
                        <span class="trade-label">Amount</span>
                        <span class="trade-value trade-size">${trade.position_size}</span>
                      </div>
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
            createElement.innerHTML =               
                        `<div class="trade-header">
                        <span class="trade-symbol">${trade.symbol}</span>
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

    if (orderType === 'limit' && !buy_price) {
        alert('Please enter buy price for limit order');
        return;
    }

    const data = {
        symbol,
        orderType,
        buy_price: orderType === 'limit' ? buy_price : null,
        amount,
        tp,
        sl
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
            el.className = 'trade-item';
            el.dataset.orderId = order.order_id;
            el.innerHTML = `
                <div class="trade-data">
                    <span class="trade-symbol">${order.symbol}</span>
                    <span class="trade-buy-price">${order.buy_price}</span>
                    <span class="trade-pct">${order.current_price}</span>
                </div>
                <div class="trade-actions">
                    <button class="close-trade-btn" onclick="cancelOpenOrder(${order.order_id})">Cancel</button>
                </div>`;
            list.appendChild(el);
        });
    } catch (err) {
        console.error('Failed to load open orders:', err);
    }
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