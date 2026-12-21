import axios from "axios";

// Same origin: the web nginx proxies /finances/_api/ to the API. The session
// is an HttpOnly cookie the browser sends by itself; scripts never see it.
const API = axios.create({
  baseURL: import.meta.env.VITE_API_URL || `${import.meta.env.BASE_URL}_api`.replace(/\/{2,}/g, "/"),
  withCredentials: true,
  // The API refuses state-changing requests without this header (CSRF).
  headers: { "X-Requested-With": "fetch" },
});

// Listeners for 401 (signed out) and 403 (role cannot do this).
const listeners = { unauthorized: [], forbidden: [] };
export function onApiEvent(name, fn) {
  listeners[name].push(fn);
}

API.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status;
    const url = error?.config?.url || "";
    if (status === 401 && !url.includes("/auth/login") && !url.includes("/auth/me")) {
      listeners.unauthorized.forEach((fn) => fn());
    } else if (status === 403) {
      listeners.forbidden.forEach((fn) => fn(error?.response?.data?.detail));
    }
    return Promise.reject(error);
  }
);

class ApiRequests {
  // --- Sign-in and account ---
  static getAuthStatus() {
    return API.get("/auth/status");
  }

  static login(data) {
    return API.post("/auth/login", data);
  }

  static logout() {
    return API.post("/auth/logout");
  }

  static getMe() {
    return API.get("/auth/me");
  }

  static updateAccount(data) {
    return API.patch("/auth/account", data);
  }

  // --- Your phone notifications (ntfy) ---
  static getNotifications() {
    return API.get("/notifications");
  }

  static turnOnNotifications(hour) {
    return API.post("/notifications/ntfy", { hour });
  }

  static setNotificationHour(hour) {
    return API.patch("/notifications", { hour });
  }

  static turnOffNotifications() {
    return API.delete("/notifications");
  }

  static testNotification() {
    return API.post("/notifications/test");
  }

  static getMyAiUsage() {
    return API.get("/ai/usage");
  }

  // --- Users (admin) ---
  static getUsers() {
    return API.get("/admin/users");
  }

  static createUser(data) {
    return API.post("/admin/users", data);
  }

  static updateUser(userId, data) {
    return API.patch(`/admin/users/${userId}`, data);
  }

  static resetUserPassword(userId, password) {
    return API.post(`/admin/users/${userId}/password`, { password });
  }

  static deleteUser(userId) {
    return API.delete(`/admin/users/${userId}`);
  }

  static getAuditLog(limit = 100) {
    return API.get("/admin/audit", { params: { limit } });
  }

  // --- Linked accounts through SimpleFIN (admin) ---
  static getSimpleFinSettings() {
    return API.get("/admin/simplefin");
  }

  static addSimpleFinConnection(data) {
    return API.post("/admin/simplefin/connections", data);
  }

  static refreshSimpleFinConnection(id) {
    return API.post(`/admin/simplefin/connections/${id}/refresh`);
  }

  static deleteSimpleFinConnection(id) {
    return API.delete(`/admin/simplefin/connections/${id}`);
  }

  static previewSimpleFinAccount(connectionId, accountId) {
    return API.get(`/admin/simplefin/connections/${connectionId}/preview`, { params: { account: accountId } });
  }

  static saveSimpleFinAccount(data) {
    return API.put("/admin/simplefin/accounts", data);
  }

  static syncSimpleFinNow() {
    return API.post("/admin/simplefin/sync");
  }

  static getSimpleFinDuplicates() {
    return API.get("/admin/simplefin/duplicates");
  }

  static deleteSimpleFinDuplicate(transactionId) {
    return API.delete(`/admin/simplefin/duplicates/${transactionId}`);
  }

  static dismissSimpleFinDuplicate(a, b) {
    return API.post("/admin/simplefin/duplicates/dismiss", { a, b });
  }

  // --- AI (admin) ---
  static getAiSettings() {
    return API.get("/admin/ai");
  }

  static createAiProvider(data) {
    return API.post("/admin/ai/providers", data);
  }

  static updateAiProvider(id, data) {
    return API.patch(`/admin/ai/providers/${id}`, data);
  }

  static deleteAiProvider(id) {
    return API.delete(`/admin/ai/providers/${id}`);
  }

  static testAiProvider(id, model) {
    return API.post(`/admin/ai/providers/${id}/test`, { model });
  }

  static saveAiRoute(route, data) {
    return API.put(`/admin/ai/routes/${route}`, data);
  }

  static setAiLimit(userId, monthlyUsd) {
    return API.put(`/admin/ai/limits/${userId}`, { monthly_usd: monthlyUsd });
  }

  static refineNow() {
    return API.post("/admin/ai/refine-now");
  }

  static suggestCategories() {
    return API.post("/transactions/suggest");
  }

  static scanImports() {
    return API.post("/transactions/scan");
  }

  // Category rules, and the rules the app suggests from past choices.
  static getRules() {
    return API.get("/rules");
  }

  static previewRule(rule) {
    return API.post("/rules/preview", rule);
  }

  static createRule(rule) {
    return API.post("/rules", rule);
  }

  static updateRule(id, rule) {
    return API.put(`/rules/${id}`, rule);
  }

  static deleteRule(id) {
    return API.delete(`/rules/${id}`);
  }

  static applyRules() {
    return API.post("/rules/apply");
  }

  static getRuleSuggestions() {
    return API.get("/rules/suggestions");
  }

  static dismissRuleSuggestion(suggestion) {
    return API.post("/rules/suggestions/dismiss", {
      match_type: suggestion.match_type,
      pattern: suggestion.pattern,
      category: suggestion.category,
    });
  }

  static getCategories() {
    const url = "/categories";
    return API.get(url);
  }

  static getNewTransactions() {
    const url = "/transactions/uncategorized";
    return API.get(url);
  }

  static getAllTransactions() {
    const url = "/transactions";
    return API.get(url);
  }

  static updateTransactionCategory(transaction) {
    const url = "/transactions";
    return API.post(url, { id: transaction.id, category: transaction.category });
  }

  static addTransaction(data) {
    const url = "/transactions/add";
    return API.post(url, data);
  }

  static uploadTransactions(file, card) {
    const url = "/transactions/upload";
    const form = new FormData();
    form.append("file", file);
    if (card) form.append("card", card);
    return API.post(url, form, {
      headers: { "Content-Type": "multipart/form-data" },
    });
  }

  static getSpendingPast30Categorized() {
    const url = "/spending/thismonth";
    return API.get(url);
  }

  static getSpendingLastMonthCategorized() {
    const url = "/spending/lastmonth";
    return API.get(url);
  }

  static getSpendingForSpecificMonth(month, year) {
    const url = `/spending/specific/${month}/${year}`;
    return API.get(url);
  }

  static getSpendingYearToDate() {
    const url = "/spending/yeartodate";
    return API.get(url);
  }

  static getSpendingYearToDateCategorized() {
    const url = "/spending/yeartodate/categorized";
    return API.get(url);
  }

  static getSpendingRelativeToIncome() {
    const url = "/spending/yeartodate/realtivetoincome";
    return API.get(url);
  }

  static getFiftyThirtyTwenty() {
    const url = "/spending/yeartodate/fiftythirtytwenty";
    return API.get(url);
  }

  static getSpendingPast12Months() {
    const url = "/spending/past12months/relativetoincome";
    return API.get(url);
  }

  static getTransactionsByCategory(category, month, year) {
    const url = `/spending/transactions/${category}/${month}/${year}`;
    return API.get(url);
  }

  static getSpendingByCategoryForMonth(month, year) {
    const url = `/spending/ytd/month/${month}/${year}`;
    return API.get(url);
  }

  static getSpendingByMonthForCategory(category, year) {
    const url = `/spending/ytd/category/${category}/${year}`;
    return API.get(url);
  }

  static getMonthlyReport(month, year) {
    const url = `/reports/monthly/${month}/${year}`;
    return API.get(url);
  }

  static sendMonthlyReportEmail(data) {
    const url = "/reports/email";
    return API.post(url, data);
  }

  static getIncome() {
    const url = "/income";
    return API.get(url);
  }

  static addIncome(data) {
    const url = "/income";
    return API.post(url, data);
  }

  static updateIncome(data) {
    const url = "/income/update";
    return API.post(url, data);
  }

  static getRent() {
    const url = "/rent";
    return API.get(url);
  }

  static addRent(data) {
    const url = "/rent";
    return API.post(url, data);
  }

  static updateRent(data) {
    const url = "/rent/update";
    return API.post(url, data);
  }

  static getMoneyTransfers() {
    const url = "/moneytransfers";
    return API.get(url);
  }

  static addMoneyTransfer(data) {
    const url = "/moneytransfers";
    return API.post(url, data);
  }

  static updateMoneyTransfer(data) {
    const url = "/moneytransfers/update";
    return API.post(url, data);
  }

  static deleteMoneyTransfer(item_id) {
    const url = "/moneytransfers/delete/" + item_id;
    return API.post(url);
  }

  static getNetWorth() {
    const url = "/networth";
    return API.get(url);
  }

  static getNetWorthForecast() {
    const url = "/networth/forecast";
    return API.get(url);
  }

  static getNetWorthAccounts() {
    const url = "/networth/accounts";
    return API.get(url);
  }

  static addNetWorth(data) {
    const url = "/networth";
    return API.post(url, data);
  }

  static getStockVestingSchedule() {
    const url = "/networth/stockvesting";
    return API.get(url);
  }

  static addStockVestingSchedule(data) {
    const url = "/networth/stockvesting";
    return API.post(url, data);
  }

  static endStockVestingSchedule(data) {
    const url = "/networth/stockvesting/end";
    return API.post(url, data);
  }

  static getBudget() {
    const url = "/budget";
    return API.get(url);
  }

  static addBudget(data) {
    const url = "/budget/add";
    return API.post(url, data);
  }

  static updateBudget(data) {
    const url = "/budget/update";
    return API.patch(url, data);
  }

  static deleteBudget(data) {
    const url = "/budget/delete";
    return API.post(url, data);
  }

  static getMoneySchedule(start, end) {
    const url = `/moneyschedule?start=${start}&end=${end}`;
    return API.get(url);
  }

  static addMoneyScheduleItem(data) {
    const url = "/moneyschedule/add";
    return API.post(url, data);
  }

  static updateMoneyScheduleItem(data) {
    const url = "/moneyschedule/update";
    return API.post(url, data);
  }

  static deleteMoneyScheduleItem(id) {
    const url = `/moneyschedule/${id}`;
    return API.delete(url);
  }

  static getRecurringDefaults() {
    const url = "/moneyschedule/recurring";
    return API.get(url);
  }

  static addRecurringDefault(data) {
    const url = "/moneyschedule/recurring";
    return API.post(url, data);
  }

  static updateRecurringDefault(data) {
    const url = "/moneyschedule/recurring/update";
    return API.post(url, data);
  }

  static deleteRecurringDefault(id) {
    const url = `/moneyschedule/recurring/${id}`;
    return API.delete(url);
  }

  // Investment history (monthly contribution amounts with effective start months)
  static getInvestmentHistory() {
    const url = "/investments";
    return API.get(url);
  }

  static addInvestment(data) {
    const url = "/investments";
    return API.post(url, data);
  }

  static updateInvestment(data) {
    const url = "/investments/update";
    return API.post(url, data);
  }

  static deleteInvestment(id) {
    const url = `/investments/${id}`;
    return API.delete(url);
  }

  static getRetirementForecast(data) {
    const url = "/retirement/forecast";
    return API.post(url, data);
  }

  static getRetirementCoast(data) {
    const url = "/retirement/coast";
    return API.post(url, data);
  }

  // Balance Sheet API methods
  static getBalanceSheet() {
    const url = "/balance-sheet";
    return API.get(url);
  }

  static createBalanceSheetItem(data) {
    const url = "/balance-sheet";
    return API.post(url, data);
  }

  static updateBalanceSheetItem(itemId, data) {
    const url = `/balance-sheet/${itemId}`;
    return API.put(url, data);
  }

  static archiveBalanceSheetItem(itemId) {
    const url = `/balance-sheet/${itemId}/archive`;
    return API.patch(url);
  }

  // Settings / presets API methods
  static getSettings() {
    const url = "/settings";
    return API.get(url);
  }

  static updateSettings(data) {
    const url = "/settings";
    return API.patch(url, data);
  }

  // Backup & restore API methods
  static listBackups() {
    const url = "/backup/list";
    return API.get(url);
  }

  static createBackup() {
    const url = "/backup/create";
    return API.post(url);
  }

  static deleteBackup(filename) {
    const url = `/backup/${encodeURIComponent(filename)}`;
    return API.delete(url);
  }

  static downloadBackup(filename) {
    const url = `/backup/download/${encodeURIComponent(filename)}`;
    return API.get(url, { responseType: "blob" });
  }

  static getUpdate() {
    return API.get("/admin/update");
  }

  static startUpdate(to) {
    return API.post("/admin/update", { to });
  }

  static exportBackup() {
    const url = "/backup/export";
    return API.get(url, { responseType: "blob" });
  }

  static restoreBackup(file, currentPassword) {
    const url = "/backup/restore";
    const form = new FormData();
    form.append("file", file);
    form.append("current_password", currentPassword);
    return API.post(url, form, {
      headers: { "Content-Type": "multipart/form-data" },
    });
  }
}

export default ApiRequests;
