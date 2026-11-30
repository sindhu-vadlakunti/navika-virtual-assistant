// script.js — drives the 3D ASR chat UI and talks to the FastAPI backend

const API_BASE = ""; // same origin as this page (served by rag_server.py)
// Visible build stamp: <html data-build> and the console show which script is running.
const NAVIKA_BUILD = "2026-10-30.assistant-resources-7";
document.documentElement.dataset.build = NAVIKA_BUILD;
console.info("NAVIKA build " + NAVIKA_BUILD);
// A subsystem guide address (#subsystem/AAG) opened before sign-in is shown once the user lands.
let subsystemAddressPending = /^#subsystem(\/|$)/.test(location.hash);

async function loadAuthenticatedLibraryImage(image) {
  const url = image?.dataset?.lazySrc;
  if (!url || image.dataset.loading === "true") return;
  delete image.dataset.lazySrc;
  image.dataset.loading = "true";
  image.closest(".vl-ph, .tools-tile--photo")?.classList.add("is-loading");
  try {
    const response = await fetch(url, { headers: authHeaders() });
    if (handleUnauthorized(response)) throw new Error("Session expired");
    if (!response.ok) throw new Error("Image unavailable");
    const objectUrl = URL.createObjectURL(await response.blob());
    image.onload = () => URL.revokeObjectURL(objectUrl);
    image.onerror = () => { URL.revokeObjectURL(objectUrl); image.hidden = true; image.closest(".vl-ph, .tools-tile--photo")?.classList.add("is-image-fallback"); };
    image.src = objectUrl;
    image.hidden = false;
    image.closest(".vl-ph, .tools-tile--photo")?.classList.remove("is-loading", "is-image-fallback");
  } catch (_) {
    image.hidden = true;
    image.closest(".vl-ph, .tools-tile--photo")?.classList.remove("is-loading");
    image.closest(".vl-ph, .tools-tile--photo")?.classList.add("is-image-fallback");
  } finally { delete image.dataset.loading; }
}

// Light or dark theme. index.html's <head> script has already applied the saved
// choice ("navika-theme") or the computer's setting; the sidebar switch changes
// it. The old "theme" key belonged to a retired theme system.
localStorage.removeItem("theme");
const themeToggle = document.getElementById("theme-toggle");
function showThemeChoice() {
  const dark = document.documentElement.getAttribute("data-theme") === "dark";
  themeToggle.setAttribute("aria-pressed", String(dark));
  themeToggle.setAttribute("aria-label", dark ? "Dark theme on. Switch to light theme" : "Dark theme off. Switch to dark theme");
  document.getElementById("theme-toggle-label").textContent = dark ? "LIGHT THEME" : "DARK THEME";
}
function setTheme(theme, save) {
  document.documentElement.setAttribute("data-theme", theme);
  if (save) { try { localStorage.setItem("navika-theme", theme); } catch (_) {} }
  // The Screen Cast panel is a separate page in a frame (same site): theme it too.
  try { document.getElementById("screen-cast-frame")?.contentDocument?.documentElement.setAttribute("data-theme", theme); } catch (_) {}
  showThemeChoice();
}
themeToggle.addEventListener("click", () => {
  setTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark", true);
});
// Until a choice is saved, follow the computer if its setting changes.
matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", event => {
  let saved = null;
  try { saved = localStorage.getItem("navika-theme"); } catch (_) {}
  if (!saved) setTheme(event.matches ? "dark" : "light", false);
});
showThemeChoice();
try { localStorage.removeItem("navika_remembered_username"); } catch (_) {}
const appSidebar = document.getElementById("app-sidebar");
const sidebarButtons = document.querySelectorAll("#app-sidebar [data-screen]");
const technicalLibraryFolder = document.getElementById("technical-library-folder");
const technicalLibraryToggle = document.getElementById("technical-library-toggle");
const technicalLibraryNavButtons = document.querySelectorAll("[data-library-nav]");
const sideAdminBtn = document.getElementById("side-admin-btn");
const sideSuperadminBtn = document.getElementById("side-superadmin-btn");
const sideAdminNavigation = document.querySelector(".side-admin-navigation");
const sidebarToggle = document.getElementById("sidebar-toggle");
const sidebarScrim = document.getElementById("sidebar-scrim");
const sideUserRole = document.getElementById("side-user-role");
const sideUsbStatus = document.getElementById("side-usb-status");
const sideUsbStatusText = document.getElementById("side-usb-status-text");

function setSidebarOpen(open) {
  const mobile = window.matchMedia("(max-width: 860px)").matches;
  const visible = Boolean(currentUser) && (!mobile || open);
  appSidebar?.classList.toggle("mobile-open", mobile && open);
  appSidebar?.setAttribute("aria-hidden", String(!visible));
  sidebarToggle?.setAttribute("aria-expanded", String(mobile && open));
  sidebarToggle?.setAttribute("aria-label", mobile && open ? "Close navigation" : "Open navigation");
  if (sidebarScrim) {
    sidebarScrim.hidden = !(mobile && open);
    sidebarScrim.classList.toggle("visible", mobile && open);
  }
}

function closeMobileSidebar() { setSidebarOpen(false); }

sidebarToggle?.addEventListener("click", () => setSidebarOpen(!appSidebar?.classList.contains("mobile-open")));
sidebarScrim?.addEventListener("click", closeMobileSidebar);
window.addEventListener("resize", () => setSidebarOpen(false));

const loadingScreen = document.getElementById("loading-screen");
const loadingStatus = document.getElementById("loading-status");
// Role pick and credentials live on one screen -- see setActiveRole() --
// rather than a role-select page that navigates to a separate login page.
const authScreen = document.getElementById("auth-screen");
const authRoleToggle = document.getElementById("auth-role-toggle");
const authRoleDesc = document.getElementById("auth-role-desc");
const roleAdminBtn = document.getElementById("role-admin-btn");
const roleUserBtn = document.getElementById("role-user-btn");
const loginUsername = document.getElementById("login-username");
const loginPassword = document.getElementById("login-password");
const loginPasswordToggle = document.getElementById("login-password-toggle");
const loginBtn = document.getElementById("login-btn");
const loginError = document.getElementById("login-error");
const loginForm = document.getElementById("login-form");
const loginBtnLabel = document.getElementById("login-btn-label");
const loginUsernameWrap = document.getElementById("login-username-wrap");
const loginPasswordWrap = document.getElementById("login-password-wrap");
const loginUsernameMsg = document.getElementById("login-username-msg");
const loginPasswordMsg = document.getElementById("login-password-msg");
const adminPanel = document.getElementById("admin-panel");
const superadminPanel = document.getElementById("superadmin-panel");
const navikaIntro = document.getElementById("navika-intro");
const navikaAvatar = document.getElementById("navika-avatar");
const navikaHuman = document.getElementById("navika-human");
const navikaIntroVideo = document.getElementById("navika-intro-video");
const homeNavikaNavyDayVideo = document.getElementById("home-navika-navyday-video");
const homeNavikaVideo = document.getElementById("home-navika-video");
const homeNavikaIdleVideo = document.getElementById("home-navika-idle-video");
const homeVideoSoundBtn = document.getElementById("home-video-sound-btn");
const navikaStatus = document.getElementById("navika-status");
const navikaGreeting = document.getElementById("navika-greeting");
const navikaStartBtn = document.getElementById("navika-start-btn");
const navikaSkipBtn = document.getElementById("navika-skip-btn");
const adminCloseBtn = document.getElementById("admin-close-btn");
const adminMessage = document.getElementById("admin-message");
const adminUsersBody = document.getElementById("admin-users-body");
const adminUserSearch = document.getElementById("admin-user-search");
const adminUsersTotal = document.getElementById("admin-users-total");
const adminUsersAdmin = document.getElementById("admin-users-admin");
const adminUsersStandard = document.getElementById("admin-users-standard");
const addUserFullname = document.getElementById("add-user-fullname");
const addUserUsername = document.getElementById("add-user-username");
const addUserPassword = document.getElementById("add-user-password");
const addUserPermissions = document.getElementById("add-user-permissions");
const addUserBtn = document.getElementById("add-user-btn");
const logbookImportCard = document.getElementById("logbook-import-card");
const logbookImportFile = document.getElementById("logbook-import-file");
const logbookImportBtn = document.getElementById("logbook-import-btn");
const logbookImportTemplateBtn = document.getElementById("logbook-import-template-btn");
const logbookImportMessage = document.getElementById("logbook-import-message");
const logbookImportOpenBtn = document.getElementById("logbook-import-open");
const logbookImportDrop = document.getElementById("logbook-import-drop");
const logbookImportFilename = document.getElementById("logbook-import-filename");
const logbookImportDropHint = document.getElementById("logbook-import-drophint");
const userBadge = document.getElementById("user-badge");
const hubBtn = document.getElementById("hub-btn");
const app = document.getElementById("app");
const chatLog = document.getElementById("chat-log");
const assistantComposer = app?.querySelector(".assistant-composer");
// Reserve the actual composer height, including expanded microphone settings.
if (assistantComposer && typeof ResizeObserver !== "undefined") {
  new ResizeObserver(() => {
    if (assistantComposer.offsetHeight) {
      const atBottom = app.getClientRects().length &&
        document.documentElement.scrollHeight - window.innerHeight - window.scrollY < 4;
      app.style.setProperty("--assistant-composer-height", `${assistantComposer.offsetHeight}px`);
      if (atBottom) scrollAssistantToBottom();
    }
  }).observe(assistantComposer);
}
let assistantScrollFrame = null;
function scrollAssistantToBottom() {
  if (assistantScrollFrame !== null) cancelAnimationFrame(assistantScrollFrame);
  assistantScrollFrame = requestAnimationFrame(() => {
    assistantScrollFrame = null;
    if (app.getClientRects().length) {
      window.scrollTo({ top:document.documentElement.scrollHeight, behavior:"instant" });
    }
  });
}
const questionInput = document.getElementById("question-input");
const sendBtn = document.getElementById("send-btn");
const micBtn = document.getElementById("mic-btn");
const micDeviceSelect = document.getElementById("mic-device-select");
const micSetupBtn = document.getElementById("mic-setup-btn");
const healthStatus = document.getElementById("health-status");
const voiceStatus = document.getElementById("voice-status");
const assistantWelcome = document.getElementById("assistant-welcome");
const assistantNewChatBtn = document.getElementById("assistant-new-chat-btn");

const hubScreen = document.getElementById("hub-screen");
const hubUserBadge = document.getElementById("hub-user-badge");
const hubLogoutBtn = document.getElementById("hub-logout-btn");
const hubAssistantBtn = document.getElementById("hub-assistant-btn");
const homeConversationForm = document.getElementById("home-conversation-form");
const homePromptInput = document.getElementById("home-prompt-input");
const maintenanceSetupOverlay = document.getElementById("maintenance-setup-overlay");
const maintenanceBaselineDate = document.getElementById("maintenance-baseline-date");
const maintenanceSetupSave = document.getElementById("maintenance-setup-save");
const maintenanceSetupMessage = document.getElementById("maintenance-setup-message");
const maintenanceSetupTasks = document.getElementById("maintenance-setup-tasks");
const maintenanceDecisionOverlay = document.getElementById("maintenance-decision-overlay");
const maintenanceDecisionSummary = document.getElementById("maintenance-decision-summary");
const maintenanceDecisionList = document.getElementById("maintenance-decision-list");
const maintenanceDecisionSkip = document.getElementById("maintenance-decision-skip");
const maintenanceDecisionContinue = document.getElementById("maintenance-decision-continue");
const maintenanceDecisionMessage = document.getElementById("maintenance-decision-message");
const hubNotificationsBtn = document.getElementById("hub-notifications-btn");
const maintenanceNotificationBadge = document.getElementById("maintenance-notification-badge");
const maintenanceNotificationScrim = document.getElementById("maintenance-notification-scrim");
const maintenanceNotificationDrawer = document.getElementById("maintenance-notification-drawer");
const maintenanceNotificationClose = document.getElementById("maintenance-notification-close");
const maintenanceNotificationList = document.getElementById("maintenance-notification-list");
const maintenanceOpenCenterBtn = document.getElementById("maintenance-open-center-btn");
const maintenanceNotificationToast = document.getElementById("maintenance-notification-toast");
const maintenanceToastTitle = document.getElementById("maintenance-toast-title");
const maintenanceToastText = document.getElementById("maintenance-toast-text");
const hubLogbookBtn = document.getElementById("hub-logbook-btn");
const hubDocumentsBtn = document.getElementById("hub-documents-btn");
const hubScreenCastBtn = document.getElementById("hub-screen-cast-btn");
const screenCastScreen = document.getElementById("screen-cast-screen");
const screenCastBackBtn = document.getElementById("screen-cast-back-btn");
const screenCastFrame = document.getElementById("screen-cast-frame");
const questRecordStartBtn = document.getElementById("quest-record-start-btn");
const questRecordStopBtn = document.getElementById("quest-record-stop-btn");
const questRecordingTimer = document.getElementById("quest-recording-timer");
const questRecordingStatus = document.getElementById("quest-recording-status");
const questRecordingOverlay = document.getElementById("quest-recording-overlay");
const questRecordingForm = document.getElementById("quest-recording-form");
const questRecordingName = document.getElementById("quest-recording-name");
const questRecordingTags = document.getElementById("quest-recording-tags");
const questRecordingMessage = document.getElementById("quest-recording-message");
const questRecordingDiscardBtn = document.getElementById("quest-recording-discard-btn");
const questRecordingPreview = document.getElementById("quest-recording-preview");
const visualGuideHandoff = document.getElementById("visual-guide-handoff");
const visualGuideHandoffTitle = document.getElementById("visual-guide-handoff-title");
const visualGuideHandoffStatus = document.getElementById("visual-guide-handoff-status");
const visualGuideConnectBtn = document.getElementById("visual-guide-connect-btn");
const visualGuideChoiceOverlay = document.getElementById("visual-guide-choice-overlay");
const visualGuideChoiceTitle = document.getElementById("visual-guide-choice-title");
const visualGuideChoiceStatus = document.getElementById("visual-guide-choice-status");
const visualGuideSendBtn = document.getElementById("visual-guide-send-btn");
const visualGuideLiveBtn = document.getElementById("visual-guide-live-btn");
const visualGuideCancelBtn = document.getElementById("visual-guide-cancel-btn");
const visualGuideDevice = document.getElementById("visual-guide-device");
const visualGuideDeviceText = document.getElementById("visual-guide-device-text");
const validationScreen = document.getElementById("validation-screen");
const validationBackBtn = document.getElementById("validation-back-btn");
const validationSetupPanel = document.getElementById("validation-setup-panel");
const validationWorkflowSummary = document.getElementById("validation-workflow-summary");
const validationDeviceSelect = document.getElementById("validation-device-select");
const validationStartBtn = document.getElementById("validation-start-btn");
const validationSetupMessage = document.getElementById("validation-setup-message");
const validationActiveArea = document.getElementById("validation-active-area");
const validationFaultLabel = document.getElementById("validation-fault-label");
const validationSubsystemLabel = document.getElementById("validation-subsystem-label");
const validationSessionStatus = document.getElementById("validation-session-status");
const validationStepCount = document.getElementById("validation-step-count");
const validationProgressFill = document.getElementById("validation-progress-fill");
const validationStepTitle = document.getElementById("validation-step-title");
const validationStepInstruction = document.getElementById("validation-step-instruction");
const validationCameraGuidance = document.getElementById("validation-camera-guidance");
const validationAnimation = document.getElementById("validation-animation");
const validationPauseBtn = document.getElementById("validation-pause-btn");
const validationResumeBtn = document.getElementById("validation-resume-btn");
const validationHelpBtn = document.getElementById("validation-help-btn");
const validationHistory = document.getElementById("validation-history");
const validationCameraVideo = document.getElementById("validation-camera-video");
const validationEvidenceHeading = document.getElementById("validation-evidence-heading");
const validationEvidencePreview = document.getElementById("validation-evidence-preview");
const validationRemoteCamera = document.getElementById("validation-remote-camera");
const validationLocalCameraActions = document.getElementById("validation-local-camera-actions");
const validationRemoteStatus = document.getElementById("validation-remote-status");
const validationCameraCanvas = document.getElementById("validation-camera-canvas");
const validationFileInput = document.getElementById("validation-file-input");
const validationCameraBtn = document.getElementById("validation-camera-btn");
const validationCaptureBtn = document.getElementById("validation-capture-btn");
const validationFileBtn = document.getElementById("validation-file-btn");
const validationSubmitBtn = document.getElementById("validation-submit-btn");
const validationResult = document.getElementById("validation-result");

const logbookScreen = document.getElementById("logbook-screen");
const logbookBackBtn = document.getElementById("logbook-back-btn");
const logbookPrevMonth = document.getElementById("logbook-prev-month");
const logbookNextMonth = document.getElementById("logbook-next-month");
const logbookMonthLabel = document.getElementById("logbook-month-label");
const logbookSummaryBody = document.getElementById("logbook-summary-body");
const logbookKpis = document.getElementById("logbook-kpis");
const logbookMonthlyFlow = document.getElementById("logbook-monthly-flow");
const logbookSummaryDetailsBtn = document.getElementById("logbook-summary-details-btn");
const logbookViewButtons = document.querySelectorAll("[data-logbook-view]");
const logbookViewCounts = document.querySelectorAll("[data-logbook-count]");
const logbookTableHead = document.getElementById("logbook-table-head");
const logbookMessage = document.getElementById("logbook-message");
// The "Add Logbook Entry" popup is a position:fixed, z-index:1200 overlay —
// #logbook-message sits in the ordinary page flow behind it, so any message
// written there while the popup is open is real but invisible, which is
// exactly what "I can't save" looked like: validation was correctly
// rejecting the entry, the technician just never saw why. This message
// lives inside the popup itself instead.
const logbookFormMessage = document.getElementById("logbook-form-message");
const logbookNewEntryBtn = document.getElementById("logbook-new-entry-btn");
const logbookBody = document.getElementById("logbook-body");
const logbookSearch = document.getElementById("logbook-search");
const logbookStatusFilter = document.getElementById("logbook-status-filter");
const logbookResultsSummary = document.getElementById("logbook-results-summary");
const logbookPagePrev = document.getElementById("logbook-page-prev");
const logbookPageNext = document.getElementById("logbook-page-next");
const logbookPageLabel = document.getElementById("logbook-page-label");
const logbookDetailOverlay = document.getElementById("logbook-detail-overlay");
const logbookDetailTitle = document.getElementById("logbook-detail-title");
const logbookDetailContent = document.getElementById("logbook-detail-content");
const toolDetailOverlay = document.getElementById("tool-detail-overlay");
const toolDetailTitle = document.getElementById("tool-detail-title");
const toolDetailContent = document.getElementById("tool-detail-content");
const lbAddCard = document.getElementById("logbook-add-card");
const lbFormHeading = document.getElementById("logbook-form-heading");
const lbAddSaveBtn = document.getElementById("lb-add-save-btn");
const lbAddCancelBtn = document.getElementById("lb-add-cancel-btn");
const lbFields = {
  record_type: document.getElementById("lb-add-record-type"),
  date_occurred: document.getElementById("lb-add-date-occurred"),
  defect: document.getElementById("lb-add-defect"),
  cause: document.getElementById("lb-add-cause"),
  action_taken: document.getElementById("lb-add-action"),
  undertaken_by: document.getElementById("lb-add-undertaken"),
  dart_no: document.getElementById("lb-add-dart"),
  spares_used: document.getElementById("lb-add-spares"),
  taken_on_hand: document.getElementById("lb-add-taken"),
  completed_on: document.getElementById("lb-add-completed"),
  remarks: document.getElementById("lb-add-remarks"),
  video: document.getElementById("lb-add-video"),
  asset_name: document.getElementById("lb-add-asset-name"),
  asset_id: document.getElementById("lb-add-asset-id"),
  asset_serial: document.getElementById("lb-add-asset-serial"),
  asset_location: document.getElementById("lb-add-asset-location"),
  reported_by: document.getElementById("lb-add-reported-by"),
  work_status: document.getElementById("lb-add-work-status"),
  diagnosis: document.getElementById("lb-add-diagnosis"),
  actual_work: document.getElementById("lb-add-actual-work"),
  verification_test: document.getElementById("lb-add-verification-test"),
  verification_result: document.getElementById("lb-add-verification-result"),
  verified_by: document.getElementById("lb-add-verified-by"),
  follow_up_date: document.getElementById("lb-add-follow-up-date"),
  work_started_at: document.getElementById("lb-add-work-started"),
  work_ended_at: document.getElementById("lb-add-work-ended"),
};
const lbPartsList = document.getElementById("lb-parts-list");
const lbAddPartBtn = document.getElementById("lb-add-part-btn");
const lbNoPartsUsed = document.getElementById("lb-no-parts-used");
let logbookParts = [];
let logbookFormMode = "entry";
let pendingMaintenanceTaskKey = "";

// The logbook screen animates as a full-screen panel. Keeping dialogs outside
// that animated container makes their backdrops cover the real browser window.
document.body.append(logbookDetailOverlay, lbAddCard, toolDetailOverlay);

const maintenanceScreen = document.getElementById("maintenance-screen");
const maintenanceRefreshBtn = document.getElementById("maintenance-refresh-btn");
const maintenancePageStats = document.getElementById("maintenance-page-stats");
const maintenancePageSearch = document.getElementById("maintenance-page-search");
const maintenancePageMachine = document.getElementById("maintenance-page-machine");
const maintenancePageCycle = document.getElementById("maintenance-page-cycle");
const maintenanceTabButtons = document.querySelectorAll("[data-maintenance-tab]");
const maintenanceTabCounts = document.querySelectorAll("[data-maintenance-count]");
const maintenancePageResults = document.getElementById("maintenance-page-results");
const maintenancePageMessage = document.getElementById("maintenance-page-message");
const maintenancePageList = document.getElementById("maintenance-page-list");
const maintenanceDetailOverlay = document.getElementById("maintenance-detail-overlay");
const maintenanceDetailEyebrow = document.getElementById("maintenance-detail-eyebrow");
const maintenanceDetailTitle = document.getElementById("maintenance-detail-title");
const maintenanceDetailContent = document.getElementById("maintenance-detail-content");
document.body.append(maintenanceDetailOverlay);

const documentsScreen = document.getElementById("documents-screen");
const documentsBackBtn = document.getElementById("documents-back-btn");
const documentsMessage = document.getElementById("documents-message");
const documentsSearch = document.getElementById("documents-search");

const hubReferenceBtn = document.getElementById("hub-reference-btn");
const referenceScreen = document.getElementById("reference-screen");
const referenceBackBtn = document.getElementById("reference-back-btn");
const refTabs = document.querySelectorAll(".ref-tab");
const refPanes = {
  gallery: document.getElementById("ref-pane-gallery"),
  safety: document.getElementById("ref-pane-safety"),
  tools: document.getElementById("ref-pane-tools"),
  specs: document.getElementById("ref-pane-specs"),
};
const visualLibraryScreen = document.getElementById("visual-library-screen");
const safetyLibraryScreen = document.getElementById("safety-library-screen");
const toolsLibraryScreen = document.getElementById("tools-library-screen");
const systemLibraryScreen = document.getElementById("system-library-screen");
const sparesScreen = document.getElementById("spares-screen");
const defectHistoryScreen = document.getElementById("defect-history-screen");
const referenceSectionHosts = {
  gallery: document.getElementById("visual-library-content"),
  safety: document.getElementById("safety-library-content"),
  tools: document.getElementById("tools-library-content"),
  specs: document.getElementById("system-library-content"),
};
Object.entries(refPanes).forEach(([name, pane]) => {
  if (pane && referenceSectionHosts[name]) referenceSectionHosts[name].append(pane);
});
const galleryCategoriesView = document.getElementById("gallery-categories-view");
const galleryCategoriesEl = document.getElementById("gallery-categories");
const galleryImagesView = document.getElementById("gallery-images-view");
const galleryBackToCategories = document.getElementById("gallery-back-to-categories");
const gallerySearch = document.getElementById("gallery-search");
const galleryCurrentLabel = document.getElementById("gallery-current-label");
const galleryGrid = document.getElementById("gallery-grid");
const refMediaTabs = document.querySelectorAll(".ref-media-tab");
const referenceVideosView = document.getElementById("reference-videos-view");
const referenceVideoGrid = document.getElementById("reference-video-grid");
const referenceVideoUploadOpenBtn = document.getElementById("reference-video-upload-open-btn");
const referenceVideoUploadCard = document.getElementById("reference-video-upload-card");
const referenceVideoUploadName = document.getElementById("reference-video-upload-name");
const referenceVideoUploadFile = document.getElementById("reference-video-upload-file");
const referenceVideoUploadFileName = document.getElementById("reference-video-upload-file-name");
const referenceVideoUploadBtn = document.getElementById("reference-video-upload-btn");
const referenceVideoUploadCancelBtn = document.getElementById("reference-video-upload-cancel-btn");
const referenceVideoUploadMessage = document.getElementById("reference-video-upload-message");
const videoTagInput = document.getElementById("reference-video-tag-input");
const videoTagChips = document.getElementById("reference-video-tag-chips");
const videoTagSuggestions = document.getElementById("reference-video-tag-suggestions");
const videoDescription = document.getElementById("reference-video-description");
const videoSearch = document.getElementById("reference-video-search");
const videoTagFilter = document.getElementById("reference-video-tag-filter");
const videoFolderSelect = document.getElementById("reference-video-folder");
const videoFolderNew = document.getElementById("reference-video-folder-new");
const vlFolderGrid = document.getElementById("vl-folder-grid");
const vlVideoCrumb = document.getElementById("vl-video-crumb");
const vlVideoAddHere = document.getElementById("vl-video-add-here");
const vlPicturesUploadOpen = document.getElementById("vl-pictures-upload-open");
const galleryAddHere = document.getElementById("gallery-add-here");
const vlPicturesDialog = document.getElementById("vl-pictures-dialog");
const vlPicturesCategory = document.getElementById("vl-pictures-category");
const vlPicturesNew = document.getElementById("vl-pictures-new");
const vlPicturesFile = document.getElementById("vl-pictures-file");
const vlPicturesList = document.getElementById("vl-pictures-list");
const vlPicturesMessage = document.getElementById("vl-pictures-message");
const vlPicturesSubmit = document.getElementById("vl-pictures-submit");
const videoTagsManage = document.getElementById("reference-video-tags-manage");
const videoTagsDialog = document.getElementById("video-tags-dialog");
const videoPlayerDialog = document.getElementById("reference-video-player");
const videoPlayerMedia = document.getElementById("reference-video-player-media");
document.body.append(referenceVideoUploadCard, vlPicturesDialog);
const safetySearch = document.getElementById("safety-search");
const safetyList = document.getElementById("safety-list");
const toolsSearch = document.getElementById("tools-search");
const toolsBody = document.getElementById("tools-body");
const specsContent = document.getElementById("specs-content");
const sparesSearch = document.getElementById("spares-search");
const sparesLocationFilter = document.getElementById("spares-location-filter");
const sparesCriticalityFilter = document.getElementById("spares-criticality-filter");
const sparesGrid = document.getElementById("spares-grid");
const sparesViewButtons = document.querySelectorAll("[data-spares-view]");
const sparesCatalogueView = document.getElementById("spares-catalogue-view");
const sparesConsumptionView = document.getElementById("spares-consumption-view");
const consumptionSummary = document.getElementById("consumption-summary");
const consumptionTableBody = document.getElementById("consumption-table-body");
const consumptionSubsystemGrid = document.getElementById("consumption-subsystem-grid");
const defectHistorySearch = document.getElementById("defect-history-search");
const defectHistoryFilter = document.getElementById("defect-history-filter");
const defectHistorySummary = document.getElementById("defect-history-summary");
const defectHistoryList = document.getElementById("defect-history-list");
const defectHistoryOpenLogbook = document.getElementById("defect-history-open-logbook");
const lightboxOverlay = document.getElementById("lightbox-overlay");
const lightboxImg = document.getElementById("lightbox-img");
const lightboxCaption = document.getElementById("lightbox-caption");
const lightboxClose = document.getElementById("lightbox-close");
const lightboxPrev = document.getElementById("lightbox-prev");
const lightboxNext = document.getElementById("lightbox-next");

const hubSubsystemsBtn = document.getElementById("hub-subsystems-btn");
const hubAdminBtn = document.getElementById("hub-admin-btn");
const subsystemScreen = document.getElementById("subsystem-screen");
const subsystemBackBtn = document.getElementById("subsystem-back-btn");
const subsystemPickerView = document.getElementById("subsystem-picker-view");
const subsystemTour = document.getElementById("subsystem-tour");
const subsystemTourBackBtn = document.getElementById("subsystem-tour-back-btn");
const subsystemTop = document.getElementById("subsystem-top");
const subsystemPickerActions = document.getElementById("subsystem-picker-actions");
const subsystemGuideActions = document.getElementById("subsystem-guide-actions");
const subsystemSearch = document.getElementById("subsystem-search");
const subsystemSwitch = document.getElementById("subsystem-switch");
const subsystemCardGrid = document.getElementById("subsystem-card-grid");
const tourHeroCode = document.getElementById("tour-hero-code");
const tourHeroName = document.getElementById("tour-hero-name");
const tourHeroDesc = document.getElementById("tour-hero-desc");
const tourHeroStats = document.getElementById("tour-hero-stats");
const tourModelReset = document.getElementById("tour-model-reset");
const tourSectionImages = document.getElementById("tour-section-images");
const tourImagesCount = document.getElementById("tour-images-count");
const tourFilmstrip = document.getElementById("tour-filmstrip");
const tourTabs = document.getElementById("tour-tabs");
const tourTabPanel = document.getElementById("tour-tab-panel");

const MONTH_NAMES = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
  "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"];

let audioEl = null;
let speechAudioContext = null;
let streamAudioSource = null;
let activeReadAloudState = null;
const readAloudJobs = new Map();
let mediaRecorder = null;
let recordedChunks = [];
let recordingStream = null;
let recorderOutputStream = null;
let recordingAudioContext = null;
let recordingLevelTimer = null;
let recordingMaxRms = 0;
let microphonesInitialized = false;
let assistantConversationGeneration = 0;
let discardRecordingOnStop = false;

// IDs are issued by the owner-scoped history API. The generation counter
// invalidates late replies when a conversation or account changes.
let assistantConversationId = null;
let assistantHistory = [];
let assistantHistoryUser = null;
let assistantHistoryInitialization = null;
let assistantHistoryRequest = 0;
let assistantCreatePromise = null;
let assistantBusy = false;
let assistantDeleteTarget = null; // { id, title, owner? } -- owner set for another user's conversation
// Super Admins (Platform Admin, Ship Super Admin) also see every user's history:
// the selected tab ("mine" or a username) and the other users' lists from
// /assistant/conversations/all.
let assistantHistoryScope = "mine";
let assistantAllUsers = [];
let assistantViewing = null; // another user's conversation, open read-only in the drawer
const canSeeAllHistory = () => ["superadmin", "ship_superadmin"].includes(currentUser?.role);

// Persisted to sessionStorage (not localStorage) so a page refresh mid-shift
// doesn't force a re-login, but the token still disappears when the tab/
// browser closes rather than lingering indefinitely. The password itself is
// never kept -- only the bearer token /login returns, sent as an
// Authorization header on every privileged request (see authHeaders()).
let currentUser = null; // { username, role, token, permissions }

function hasPermission(permission) {
  return isAdministrator(currentUser?.role) || currentUser?.role === "superadmin" || Boolean(currentUser?.permissions?.includes(permission));
}
// Ship administrators: Admin and the ship's Ship Super Admin (the server enforces every boundary).
function isAdministrator(role) {
  return role === "admin" || role === "ship_superadmin";
}
const ROLE_LABELS = { superadmin: "Platform Admin", ship_superadmin: "Ship Super Admin", admin: "Administrator", user: "Technician" };
try {
  const storedSession = sessionStorage.getItem("navika_session");
  if (storedSession) currentUser = JSON.parse(storedSession);
} catch (err) {
  currentUser = null;
}

function persistCurrentUser() {
  try {
    if (currentUser) sessionStorage.setItem("navika_session", JSON.stringify(currentUser));
    else sessionStorage.removeItem("navika_session");
  } catch (err) {
    // Private browsing / storage disabled -- session still works for this
    // page load, it just won't survive a refresh.
  }
}

function authHeaders() {
  return currentUser?.token ? { Authorization: "Bearer " + currentUser.token } : {};
}

function rememberActiveConversation() {
  if (!currentUser) return;
  try {
    const key = "navika_active_conversation:" + currentUser.username;
    if (assistantConversationId) sessionStorage.setItem(key, assistantConversationId);
    else sessionStorage.removeItem(key);
  } catch (_) {}
}

async function conversationRequest(path = "", options = {}) {
  const res = await fetch(API_BASE + "/assistant/conversations" + path, {
    ...options, headers: { ...authHeaders(), ...(options.headers || {}) },
  });
  if (handleUnauthorized(res)) throw new Error("Please log in again.");
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || `Server error ${res.status}`);
  return data;
}

// The conversations in the selected tab: your own, or (Super Admins) one user's.
function historyScopeItems() {
  if (assistantHistoryScope === "mine") return assistantHistory;
  return assistantAllUsers.find(user => user.username === assistantHistoryScope)?.conversations || [];
}

function renderHistoryTabs() {
  const tabs = document.getElementById("assistant-history-tabs");
  tabs.hidden = !canSeeAllHistory();
  if (tabs.hidden) { tabs.innerHTML = ""; return; }
  const entries = [["mine", "My conversations", assistantHistory.length],
    ...assistantAllUsers.map(user => [user.username, user.username, user.conversations.length])];
  tabs.innerHTML = entries.map(([scope, label, count]) => `<button type="button" role="tab" class="assistant-history-tab" data-history-scope="${escapeHtml(scope)}" aria-selected="${scope === assistantHistoryScope}">${escapeHtml(label)}<span>${count}</span></button>`).join("");
  tabs.querySelectorAll("[data-history-scope]").forEach(button => button.addEventListener("click", () => {
    assistantHistoryScope = button.dataset.historyScope;
    closeHistoryViewer();
    updateHistoryStatus();
    renderHistoryTabs();
    renderConversationHistory();
  }));
}

function updateHistoryStatus() {
  const count = historyScopeItems().length;
  const plural = count === 1 ? "" : "s";
  document.getElementById("assistant-history-status").textContent = assistantHistoryScope === "mine"
    ? `${count} saved conversation${plural}` : `${count} conversation${plural} by ${assistantHistoryScope}`;
}

function askToDeleteConversation(target) {
  assistantDeleteTarget = target;
  document.getElementById("assistant-delete-description").textContent = target.owner
    ? `This will permanently delete ${target.owner}'s conversation and its messages. The deletion is recorded in the audit log.`
    : "This will permanently delete this conversation and its messages.";
  document.getElementById("assistant-delete-name").textContent = target.title;
  document.getElementById("assistant-delete-error").textContent = "";
  document.getElementById("assistant-delete-dialog").showModal();
  document.getElementById("assistant-delete-cancel").focus();
}

function renderConversationHistory() {
  const list = document.getElementById("assistant-history-list");
  const query = document.getElementById("assistant-history-search").value.trim().toLowerCase();
  const owner = assistantHistoryScope === "mine" ? null : assistantHistoryScope;
  const items = historyScopeItems().filter(item => item.title.toLowerCase().includes(query));
  const active = id => !owner && id === assistantConversationId;
  list.innerHTML = items.map(item => `<div class="assistant-history-item ${active(item.id) ? "active" : ""}">
    <button type="button" class="assistant-history-open" data-conversation-id="${escapeHtml(item.id)}" aria-current="${active(item.id)}" title="${escapeHtml(item.title)}">
      <strong>${escapeHtml(item.title)}</strong><time datetime="${escapeHtml(item.updated_at)}">${escapeHtml(new Date(item.updated_at).toLocaleDateString())}</time>
    </button><button type="button" class="assistant-history-delete" data-delete-id="${escapeHtml(item.id)}" aria-label="Delete ${escapeHtml(item.title)}" title="Delete conversation"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5"/></svg></button>
    </div>`).join("") || `<p class="assistant-history-empty">${query ? "No matching conversations." : owner ? `${escapeHtml(owner)} has no saved conversations.` : "Start a conversation to save your queries and answers."}</p>`;
  list.querySelectorAll("[data-conversation-id]").forEach(button => {
    button.disabled = assistantBusy;
    button.addEventListener("click", () => {
      if (owner) void openOtherConversation(button.dataset.conversationId, owner);
      else void openSavedConversation(button.dataset.conversationId);
    });
  });
  list.querySelectorAll("[data-delete-id]").forEach(button => {
    button.disabled = assistantBusy;
    button.addEventListener("click", () => {
      const item = items.find(entry => entry.id === button.dataset.deleteId);
      askToDeleteConversation({ id: item.id, title: item.title, owner });
    });
  });
}

// Super Admins: another user's conversation, read-only inside the drawer so
// nothing can be added to it from here.
function showHistoryList(show) {
  ["assistant-history-list", "assistant-history-status"].forEach(id => { document.getElementById(id).hidden = !show; });
  document.querySelector("#assistant-history-drawer .assistant-history-search-row").hidden = !show;
  document.getElementById("assistant-history-viewer").hidden = show;
}

function closeHistoryViewer() {
  assistantViewing = null;
  showHistoryList(true);
}

async function openOtherConversation(id, owner) {
  const status = document.getElementById("assistant-history-status");
  status.textContent = "Opening conversation...";
  try {
    const item = await conversationRequest("/all/" + encodeURIComponent(id));
    if (assistantHistoryScope !== owner) return;
    assistantViewing = { id: item.id, title: item.title, owner };
    document.getElementById("assistant-history-viewer-title").textContent = item.title;
    document.getElementById("assistant-history-viewer-meta").textContent = `${owner} · last active ${new Date(item.updated_at).toLocaleString()} · read-only`;
    document.getElementById("assistant-history-viewer-messages").innerHTML = item.messages.map(message => `<article class="assistant-history-msg ${message.role === "user" ? "is-question" : ""}">
      <b>${message.role === "user" ? escapeHtml(owner) : "NAVIKA"}</b><p>${escapeHtml(message.content || "")}</p>
      <time datetime="${escapeHtml(message.timestamp)}">${escapeHtml(new Date(message.timestamp).toLocaleString())}</time></article>`).join("");
    showHistoryList(false);
    document.getElementById("assistant-history-viewer-back").focus();
  } catch (err) {
    updateHistoryStatus();
    status.textContent = err.message;
  }
}

function closeAssistantHistory() {
  const drawer = document.getElementById("assistant-history-drawer");
  if (drawer.open) drawer.close();
  document.getElementById("assistant-history-toggle").setAttribute("aria-expanded", "false");
}

function openAssistantHistory() {
  if (!currentUser) return;
  const drawer = document.getElementById("assistant-history-drawer");
  if (!drawer.open) drawer.showModal();
  document.getElementById("assistant-history-toggle").setAttribute("aria-expanded", "true");
  document.getElementById("assistant-history-search").focus();
  void loadConversationHistory();
}

async function loadConversationHistory() {
  if (!currentUser) return;
  const username = currentUser.username;
  const request = ++assistantHistoryRequest;
  const status = document.getElementById("assistant-history-status");
  status.textContent = "Loading conversations...";
  try {
    const [data, all] = await Promise.all([conversationRequest(), canSeeAllHistory() ? conversationRequest("/all") : null]);
    if (currentUser?.username !== username || request !== assistantHistoryRequest) return;
    assistantHistory = (data.conversations || []).filter(item => Number(item.message_count) > 0);
    // Other users only: your own are already under "My conversations".
    assistantAllUsers = (all?.users || []).filter(user => user.username !== username && user.conversations.length);
    if (assistantHistoryScope !== "mine" && !assistantAllUsers.some(user => user.username === assistantHistoryScope)) {
      assistantHistoryScope = "mine";
      closeHistoryViewer();
    }
    document.getElementById("assistant-history-note").textContent = canSeeAllHistory()
      ? "As a Super Admin you can see and delete every user's conversations. Opening or deleting someone else's is recorded in the audit log."
      : "Only you and your Super Admin can see your conversations.";
    const active = assistantHistory.find(item => item.id === assistantConversationId);
    if (active) document.getElementById("assistant-conversation-title").textContent = active.title;
    if (!assistantViewing) updateHistoryStatus();
    renderHistoryTabs();
    renderConversationHistory();
  } catch (err) {
    if (currentUser?.username === username && request === assistantHistoryRequest) status.textContent = err.message;
  }
}

async function ensureAssistantConversation() {
  if (assistantConversationId) return assistantConversationId;
  if (!currentUser) throw new Error("Please log in to save a conversation.");
  if (!assistantCreatePromise) {
    const generation = assistantConversationGeneration;
    assistantCreatePromise = conversationRequest("", { method: "POST" }).then(item => {
      if (generation !== assistantConversationGeneration) throw new Error("Conversation changed.");
      assistantConversationId = item.id;
      rememberActiveConversation();
      return item.id;
    }).finally(() => { if (generation === assistantConversationGeneration) assistantCreatePromise = null; });
  }
  return assistantCreatePromise;
}

async function openSavedConversation(id) {
  if (assistantBusy || mediaRecorder?.state === "recording") return;
  clearUserScopedClientState({ clearCaches: false });
  assistantConversationId = id;
  rememberActiveConversation();
  const generation = assistantConversationGeneration;
  setBusy(true);
  try {
    const item = await conversationRequest("/" + encodeURIComponent(id));
    if (generation !== assistantConversationGeneration) return;
    if (!Array.isArray(item.messages) || item.messages.length === 0) {
      assistantConversationId = null;
      rememberActiveConversation();
      if (assistantWelcome) assistantWelcome.hidden = false;
      closeAssistantHistory();
      return;
    }
    document.getElementById("assistant-conversation-title").textContent = item.title;
    const questions = new Map(item.messages.filter(m => m.role === "user").map(m => [m.id, m.content]));
    item.messages.forEach(message => {
      const element = message.role === "user" ? addUserMessage(message.content)
        : addBotMessage({ ...message.metadata, response: message.content, saved_history: true }, questions.get(message.reply_to) || "");
      const stamp = document.createElement("time");
      stamp.className = "assistant-message-time";
      stamp.dateTime = message.timestamp;
      stamp.textContent = new Date(message.timestamp).toLocaleString();
      element.appendChild(stamp);
      if (message.role === "user" && message.status !== "complete") {
        const note = document.createElement("small");
        note.className = "assistant-message-note";
        note.textContent = "No saved response. You can send this question again.";
        element.appendChild(note);
      }
    });
    if (!item.messages.length && assistantWelcome) assistantWelcome.hidden = false;
    renderConversationHistory();
    closeAssistantHistory();
  } catch (err) {
    if (generation !== assistantConversationGeneration) return;
    assistantConversationId = null;
    rememberActiveConversation();
    document.getElementById("assistant-history-status").textContent = err.message;
    void loadConversationHistory();
  } finally {
    if (generation === assistantConversationGeneration) { setBusy(false); questionInput.focus(); }
  }
}

async function initializeAssistantHistory() {
  if (!currentUser) return;
  if (assistantHistoryInitialization) return assistantHistoryInitialization;
  if (assistantHistoryUser === currentUser.username) { void loadConversationHistory(); return; }
  const username = currentUser.username;
  assistantHistoryUser = username;
  let activeId = null;
  try { activeId = sessionStorage.getItem("navika_active_conversation:" + username); } catch (_) {}
  const initialization = (async () => {
    if (activeId) await openSavedConversation(activeId);
    if (currentUser?.username === username) await loadConversationHistory();
  })();
  assistantHistoryInitialization = initialization;
  try { await initialization; }
  finally { if (assistantHistoryInitialization === initialization) assistantHistoryInitialization = null; }
}

// Any privileged endpoint returns 401 once its token is unknown/expired --
// a failure mode that didn't exist under the old per-request-password
// model, where credentials never "expired" mid-session.
function handleUnauthorized(res) {
  if (res.status !== 401) return false;
  if (logoutUnconfirmed) return true;
  currentUser = null;
  persistCurrentUser();
  clearUserScopedClientState();
  if (typeof showScreen === "function" && typeof authScreen !== "undefined") {
    if (typeof resetAuthScreen === "function") resetAuthScreen();
    showScreen(authScreen);
  }
  if (typeof loginError !== "undefined" && loginError) {
    loginError.textContent = "Your session expired. Please log in again.";
  }
  return true;
}
let pendingValidationContext = null;
let activeValidationSession = null;
let validationCameraStream = null;
let validationEvidenceBlob = null;
let validationPollTimer = null;
let selectedLoginRole = "user"; // "admin" | "user" -- which tab is active on the auth screen
let logbookMonth = null;
let logbookYear = null;
let logbookEditingSer = null; // null while adding a new entry, else the SER being edited
let logbookEntriesCache = [];
let logbookSummaryCache = null;
let documentsCache = [];
let homeIntroPlayed = false;
let homeVideoMode = ""; // "" | "navyday" | "intro" | "idle"

// Indian Navy Day. The special clip is date-gated, not login-gated -- it
// only plays on 4 December, any other day goes straight to the regular
// intro. Checked against the browser's local clock (this app only ever
// runs on-premises in IST, so there's no timezone drift to account for).
function isIndianNavyDay() {
  const now = new Date();
  return now.getMonth() === 11 && now.getDate() === 4;
}
let logbookPage = 1;
const LOGBOOK_PAGE_SIZE = 5;
let logbookStatus = "all";
let logbookView = "all";
let logbookPollTimer = null;
let logbookLoadInFlight = false;
let logbookRefreshQueued = false;
let logbookMutationVersion = 0;
let logbookRenderSignature = "";
// Each view's response only holds its own record type, so the tab and summary
// card counts are remembered per type and refreshed by whichever view loads.
const logbookTypeCounts = { maintenance: 0, maintenanceCompleted: 0, defect: 0 };
let latestMaintenanceSchedule = null;
let maintenanceToastShown = false;
let maintenanceToastTimer = null;
let pendingMaintenanceDecisionKeys = [];
let usbStatusTimer = null;
let pendingVisualGuideContext = null;
let activeVisualGuideSession = null;
let visualGuideDevicePollTimer = null;
let visualGuideStartInFlight = false;
const LOGBOOK_POLL_INTERVAL_MS = 2000;
const USB_STATUS_POLL_INTERVAL_MS = 3000;

function addMessage(text, cls, extraHtml) {
  app.classList.add("assistant-has-messages");
  if (assistantWelcome) assistantWelcome.hidden = true;
  const div = document.createElement("div");
  div.className = "msg " + cls;
  div.innerHTML = text + (extraHtml || "");
  chatLog.appendChild(div);
  scrollAssistantToBottom();
  return div;
}

function addThinkingMessage(label) {
  return addMessage(
    `<span class="assistant-thinking-dots" aria-hidden="true"><i></i><i></i><i></i></span><span>${escapeHtml(label || "NAVIKA is preparing guidance")}</span>`,
    "bot assistant-thinking"
  );
}

async function resetAssistantConversation() {
  if (assistantBusy) return;
  if (mediaRecorder && mediaRecorder.state === "recording") {
    setVoiceStatus("STOP THE VOICE RECORDING BEFORE STARTING A NEW CONVERSATION.");
    return;
  }
  clearUserScopedClientState({ clearCaches: false });
  closeAssistantHistory();
  rememberActiveConversation();
  questionInput.focus();
}

// Logout/session-expiry must remove user-scoped presentation state, not shared
// operational records. This also invalidates late /ask responses: a request
// that started as user A must not append its answer after user B logs in.
function clearUserScopedClientState({ clearCaches = true } = {}) {
  assistantConversationGeneration += 1;
  assistantConversationId = null;
  assistantCreatePromise = null;
  document.getElementById("assistant-conversation-title").textContent = "New conversation";
  if (clearCaches) {
    assistantHistoryRequest += 1;
    assistantHistory = [];
    assistantHistoryUser = null;
    assistantHistoryInitialization = null;
    document.getElementById("assistant-history-search").value = "";
    document.getElementById("assistant-history-status").textContent = "Your saved conversations appear here.";
    document.getElementById("assistant-delete-dialog").close();
    closeAssistantHistory();
    assistantDeleteTarget = null;
    assistantHistoryScope = "mine";
    assistantAllUsers = [];
    closeHistoryViewer();
    renderHistoryTabs();
    renderConversationHistory();
  }
  if (clearCaches) {
    logbookMutationVersion += 1;
    logbookRefreshQueued = false;
  }
  stopCurrentAudio();
  if (mediaRecorder) {
    discardRecordingOnStop = true;
    if (mediaRecorder.state === "recording") {
      try { mediaRecorder.stop(); } catch (_) {}
    } else {
      cleanupRecordingAudio();
      mediaRecorder = null;
      discardRecordingOnStop = false;
    }
  } else {
    discardRecordingOnStop = false;
  }
  micBtn.classList.remove("recording");
  setMicButtonLabel("Mic");
  micBtn.setAttribute("aria-pressed", "false");
  setBusy(false);
  setVoiceStatus("");

  // Follow-up rows sit beside their answer (not inside it), so clear them too;
  // otherwise every switched or reset conversation left its chips behind.
  chatLog.querySelectorAll(".msg, .assistant-followups").forEach(item => item.remove());
  app.classList.remove("assistant-has-messages");
  if (assistantWelcome) assistantWelcome.hidden = false;
  document.getElementById("assistant-voice-settings").hidden = true;
  document.getElementById("assistant-voice-toggle").setAttribute("aria-expanded", "false");
  questionInput.value = "";

  if (!clearCaches) return;
  if (typeof resetImportedPresentation === "function") resetImportedPresentation();
  galleryCategoriesCache = []; galleryCurrentImages = []; galleryCurrentCategory = null;
  refDataLoaded.gallery = false;
  if (typeof resetShipStorageUi === "function") resetShipStorageUi();
  if (typeof resetShipContentState === "function") resetShipContentState();
  if (homePromptInput) homePromptInput.value = "";

  logbookEntriesCache = [];
  logbookSummaryCache = null;
  logbookRenderSignature = "";
  logbookPage = 1;
  logbookMonth = null;
  logbookYear = null;
  logbookStatus = "all";
  logbookView = "all";
  documentsCache = [];
  resetVideoLibraryState();
  logbookEditingSer = null;
  logbookFormMode = "entry";
  pendingMaintenanceTaskKey = "";
  clearLogbookForm();
  stopLogbookAutoRefresh();
  logbookSearch.value = "";
  resetMaintenancePageFilters();
  documentsSearch.value = "";
  if (typeof docState !== "undefined") Object.assign(docState, { category: "all", untitled: false, sort: "recent", loaded: false });
  latestMaintenanceSchedule = null;
  pendingMaintenanceDecisionKeys = [];
  maintenanceToastShown = false;
  maintenanceNotificationBadge.hidden = true;
  maintenanceNotificationBadge.textContent = "0";
  closeMaintenanceNotifications();
  hideMaintenanceToast();
  maintenanceSetupOverlay.style.display = "none";
  maintenanceDecisionOverlay.style.display = "none";
  if (maintenanceDetailOverlay) closeMaintenanceDetail();
  if (logbookDetailOverlay) closeLogbookDetail();
  if (toolDetailOverlay) closeToolDetail();
  lbAddCard.style.display = "none";
  document.body.classList.remove("logbook-form-open", "logbook-detail-open");
  stopVisualGuideDevicePolling();
  stopValidationCamera();
  stopValidationPolling();
  pendingVisualGuideContext = null;
  activeVisualGuideSession = null;
  activeValidationSession = null;
  validationEvidenceBlob = null;
  if (visualGuideHandoff) visualGuideHandoff.hidden = true;
  if (visualGuideChoiceOverlay) visualGuideChoiceOverlay.hidden = true;
  if (activeQuestRecording?.recorder?.state === "recording") {
    stopQuestScreenRecording({ save: false });
  }
  pendingQuestRecording = null;
  if (questCastRecording) {
    // Close the MP4 cleanly while the session is still valid; it stays in the unsaved list.
    void questCastRequest("POST", "/quest/stop-recording").catch(() => {});
    questCastRecording = null;
  }
  closeQuestCastRecordingDialog();
  if (questRecordingOverlay) questRecordingOverlay.hidden = true;
  if (typeof navikaIntroTimer !== "undefined" && navikaIntroTimer) clearTimeout(navikaIntroTimer);
  navikaIntroTimer = null;
  [homeNavikaNavyDayVideo, homeNavikaVideo, homeNavikaIdleVideo].forEach(video => {
    if (!video) return;
    video.pause();
    try { video.currentTime = 0; } catch (_) {}
    showHomeVideoLayer(video, false);
  });
  if (homeVideoSoundBtn) homeVideoSoundBtn.hidden = true;
  homeIntroPlayed = false;
  homeVideoMode = "";
  if (userBadge) userBadge.style.display = "none";
  hubUserBadge.style.display = "none";
  hubAdminBtn.style.display = "none";
  sideAdminNavigation?.setAttribute("hidden", "");
  sideAdminBtn.style.display = "none";
  if (sideSuperadminBtn) sideSuperadminBtn.hidden = true;
  sideUserRole.className = "side-footer";
  sideUserRole.querySelector("b").textContent = "USER";
  sideUserRole.querySelector("small").textContent = "ACTIVE SESSION";
}

// The "How can I help?" cards are ready-made example questions, not a fill-
// in-the-blank starting point — tapping one asks it immediately, the same as
// typing it and pressing Send, so the technician sees a real answer without
// an extra step.
function useAssistantPrompt(prompt) {
  questionInput.value = prompt;
  sendQuestion();
}

function addUserMessage(text) {
  return addMessage(escapeHtml(text), "user");
}

function stampAssistantMessage(element, date = new Date()) {
  const stamp = document.createElement("time");
  stamp.className = "assistant-message-time";
  stamp.dateTime = date.toISOString();
  stamp.textContent = date.toLocaleString();
  element.appendChild(stamp);
}

// Renders one tool/material name as a chip, linking it to the Tools &
// Always keep a material interactive. The catalogue is loaded asynchronously,
// so rendering a passive chip before it arrives made the old detail popup seem
// to disappear. The popup resolves the catalogue record after the click.
function renderToolOrMaterialChip(rawName, extraClass = "") {
  const name = cleanAssistantText(rawName);
  const linkClass = [extraClass, "tool-chip-link"].filter(Boolean).join(" ");
  return `<button type="button" class="${linkClass}" data-tool="${escapeHtml(name)}" title="View tool or material details">${escapeHtml(name)}</button>`;
}

// Splits a "TOOLS REQUIRED: A | B | C" line into chips (see
// renderToolOrMaterialChip for the per-chip linking rule).
function renderToolsRequiredLine(toolListText) {
  const names = String(toolListText || "").split("|").map(part => part.trim()).filter(Boolean);
  if (!names.length) return "";
  const chips = names.map(name => renderToolOrMaterialChip(name, "chip")).join("");
  return `<div class="fault-tools-required"><b>Tools required</b><div class="chip-row">${chips}</div></div>`;
}

// Procedure steps always render as one vertical column, one step per row.
// The list uses its own assistant-procedure-* classes so no other "steps"
// style in the app can turn it into a grid (see assistant.css).
function renderProcedureList(steps) {
  return `<ol class="assistant-procedure-list">${steps.map(step => `<li class="assistant-procedure-step"><span class="assistant-procedure-number" aria-hidden="true">${escapeHtml(String(step.number))}</span><div class="assistant-procedure-text"><span class="sr-only">Step ${escapeHtml(String(step.number))}: </span><b>${escapeHtml(step.instruction)}</b>${step.note ? `<p>${escapeHtml(step.note)}</p>` : ""}</div></li>`).join("")}</ol>`;
}

function renderAnswerBlockHead(title, note) {
  return `<div class="assistant-block-head"><b>${title}</b>${note ? `<small>${note}</small>` : ""}</div>`;
}

const ASSISTANT_ICONS = {
  warning: '<path d="M12 3 2.5 20h19z"/><path d="M12 10v4M12 17h.01"/>',
  tool: '<path d="M14.5 6.5a4 4 0 0 0 5 5L21 13l-8 8a2.1 2.1 0 0 1-3-3l8-8zM14.5 6.5 16 5l3 3"/>',
};

// This is deliberately presentation-only.  The original result.response is
// retained for audio, logbook, Visual Guide and every Quest/Unity payload.
function cleanAssistantText(value) {
  return String(value || "")
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^\s*#{1,6}\s*/gm, "")
    .replace(/^\s*>\s?/gm, "")
    .replace(/\*+|__|~~|`+/g, "")
    .replace(/[ \t]+/g, " ")
    .trim();
}

function formatFixedFaultForChat(rawText) {
  const raw = cleanAssistantText(rawText);
  const lines = raw.split(/\r?\n/).map(line => cleanAssistantText(line)).filter(Boolean);
  if (!lines.length) return escapeHtml(raw);
  const title = lines.shift().replace(/:\s*$/, "");
  const steps = [];
  const notices = [];
  for (const line of lines) {
    const match = line.match(/^(?:step\s*)?(\d+)\s*[.:\-]\s*(.+)$/i);
    if (match) {
      let instruction = match[2].trim();
      instruction = instruction
        .replace(/^go to\b/i, "Proceed to")
        .replace(/^find\b/i, "Locate")
        .replace(/^check\b/i, "Inspect")
        .replace(/^in case\b/i, "If")
        .replace(/\bapproach OEM\b/i, "contact the OEM");
      steps.push({ number: steps.length + 1, instruction });
      continue;
    }
    const toolsMatch = line.match(/^tools\s+required\s*:\s*(.+)$/i);
    if (toolsMatch) {
      notices.push(renderToolsRequiredLine(toolsMatch[1]));
      continue;
    }
    notices.push(`<p>${escapeHtml(line.replace(/^safety warnings?:?/i, "Safety notice:"))}</p>`);
  }
  if (!steps.length) return escapeHtml(raw).replace(/\n/g, "<br>");
  return `<section class="fixed-fault-display"><div class="wp-eyebrow fixed-fault-label">Recommended corrective procedure</div><h3>${escapeHtml(title)}</h3><section class="assistant-procedure-block">${renderAnswerBlockHead(`Procedure &middot; ${steps.length} step${steps.length === 1 ? "" : "s"}`, "Follow in order")}${renderProcedureList(steps)}</section>${notices.length ? `<div class="fixed-fault-notices">${notices.join("")}</div>` : ""}</section>`;
}

// The generic note older answers carried under every step.
const GENERIC_STEP_NOTE = "complete this step before continuing.";
const answerTextKey = value => cleanAssistantText(value).toLowerCase().replace(/[^\w\s]/g, " ").replace(/\s+/g, " ").trim();
// Keeps items in order, drops repeats and anything already shown as a step.
function distinctAnswerItems(items, shown = new Set()) {
  const seen = new Set(shown);
  return items.filter(item => {
    const key = answerTextKey(item);
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function formatWorkAnswerForChat(plan, rawText, resources = null) {
  if (!plan || !plan.answer_type) return escapeHtml(cleanAssistantText(rawText)).replace(/\n/g, "<br>");
  const typeLabels = {
    troubleshooting: "Recommended corrective procedure",
    procedure: "Guided technical procedure",
    reference: "Technical reference",
    clarification: "Clarification needed",
    insufficient_info: "More information needed",
  };
  const title = cleanAssistantText(plan.title || typeLabels[plan.answer_type] || "Technical guidance");
  const summary = cleanAssistantText(plan.summary);
  const steps = Array.isArray(plan.steps) ? plan.steps : [];
  const stepKeys = new Set(steps.map(step => answerTextKey(step.instruction)));
  const resourceSections = resources?.sections || {};
  // Library safety checks for this work join the answer's own, shown before the steps.
  const librarySafety = (resourceSections.safety?.items || []).map(item => [item.requirement, item.warning].filter(Boolean).join(" — "));
  const safety = distinctAnswerItems([...(Array.isArray(plan.safety_notices) ? plan.safety_notices : []), ...librarySafety]);
  // Tools the library matched (with the answer's other tools) replace the plain list, so tools appear once.
  const tools = resourceSections.tools?.items?.length
    ? resourceSections.tools.items.map(item => item.name)
    : (Array.isArray(plan.tools) ? plan.tools : []);
  const checks = distinctAnswerItems(Array.isArray(plan.verification_checks) ? plan.verification_checks : [], stepKeys);
  const escalation = plan.escalation_rule && !stepKeys.has(answerTextKey(plan.escalation_rule)) ? plan.escalation_rule : "";
  const sources = Array.isArray(plan.sources) ? plan.sources : [];
  // Steps are numbered in reading order; source text can restart numbering in sub-lists.
  const procedureHtml = steps.length ? `<section class="assistant-procedure-block">${renderAnswerBlockHead(`Procedure &middot; ${steps.length} step${steps.length === 1 ? "" : "s"}`, "Follow in order")}${renderProcedureList(steps.map((step, index) => {
    const note = cleanAssistantText(step.expected_result);
    return { number: index + 1, instruction: cleanAssistantText(step.instruction), note: note.toLowerCase() === GENERIC_STEP_NOTE ? "" : note };
  }))}</section>` : "";
  const safetyHtml = safety.length ? `<section class="work-answer-safety">${renderAnswerBlockHead("Safety checks", "Read before you start")}<ul>${safety.map(item => `<li><svg viewBox="0 0 24 24" aria-hidden="true">${ASSISTANT_ICONS.warning}</svg>${escapeHtml(cleanAssistantText(item))}</li>`).join("")}</ul></section>` : "";
  // Each tool keeps the tool-chip-link hook, so selecting it still opens the
  // Tools & equipment details.
  const toolsHtml = tools.length ? `<section class="work-answer-tools">${renderAnswerBlockHead("Tools needed", `${tools.length} item${tools.length === 1 ? "" : "s"}`)}<div class="assistant-tool-cards">${tools.map(item => {
    const name = cleanAssistantText(item);
    return `<button type="button" class="tool-chip-link assistant-tool-card" data-tool="${escapeHtml(name)}" title="View tool or material details"><span class="assistant-tool-icon" aria-hidden="true"><svg viewBox="0 0 24 24">${ASSISTANT_ICONS.tool}</svg></span><b>${escapeHtml(name)}</b></button>`;
  }).join("")}</div></section>` : "";
  const checksHtml = checks.length ? `<section class="work-answer-checks">${renderAnswerBlockHead("Before you close the job")}<ul>${checks.map(item => `<li>${escapeHtml(cleanAssistantText(item))}</li>`).join("")}</ul></section>` : "";
  const escalationHtml = escalation ? `<section class="work-answer-escalation">${renderAnswerBlockHead("Escalate when needed")}<p>${escapeHtml(cleanAssistantText(escalation))}</p></section>` : "";
  const sourceHtml = sources.length ? `<footer class="work-answer-sources"><span>Grounded in</span>${sources.map(source => `<em>${escapeHtml(source.name || "Technical reference")}${source.subsystem ? ` · ${escapeHtml(source.subsystem)}` : ""}</em>`).join("")}</footer>` : "";
  const fallback = !summary && !steps.length ? `<p>${escapeHtml(cleanAssistantText(rawText)).replace(/\n/g, "<br>")}</p>` : "";
  // What was asked for comes first: a tools question shows its tools before any steps.
  const bodyHtml = resources?.primary === "tool" ? toolsHtml + safetyHtml + procedureHtml : safetyHtml + procedureHtml + toolsHtml;
  return `<section class="work-answer-card work-answer-${escapeHtml(plan.answer_type)}"><div class="wp-eyebrow work-answer-label">${escapeHtml(typeLabels[plan.answer_type] || "Technical guidance")}</div><h3>${escapeHtml(title)}</h3>${summary ? `<p class="work-answer-summary">${escapeHtml(summary)}</p>` : ""}${fallback}${bodyHtml}${checksHtml}${escalationHtml}${sourceHtml}</section>`;
}

// Logbook record type for "Record work": a reported problem is a defect, other
// procedure work (cleaning, inspection, replacement, switching) is maintenance.
// The server decides; answers saved before it did use the same rule here.
const FAULT_WORDS = /\b(?:faults?|failures?|failed|fails|failing|alarms?|errors?|not\s+working|does\s*n[o']?t\s+work|is\s*n[o']?t\s+working|defects?|defective|broken|malfunction\w*|troubleshoot\w*|tripp(?:ed|ing)|no\s+output|kharab|band\s+ho\s+gaya|kaam\s+nahi)\b/i;
function workRecordType(plan) {
  const type = plan?.work_record?.record_type;
  if (type === "defect" || type === "maintenance") return type;
  if (plan?.answer_type === "troubleshooting") return "defect";
  return FAULT_WORDS.test(String(plan?.title || "")) ? "defect" : "maintenance";
}

// Older NAVIKA server sessions can return grounded, numbered text without the
// work_answer contract.  Keep the technician experience consistent during a
// rolling update by presenting that response as the same guided work card.
// This is presentation-only: it never invents a Visual Guide or marks work as
// resolved, and the technician must still confirm actual work in the Logbook.
function legacyTextToWorkAnswer(result, originalQuestion = "") {
  const rawText = cleanAssistantText(result?.response);
  const lines = rawText.split(/\r?\n/).map(line => cleanAssistantText(line)).filter(Boolean);
  const steps = [];
  const supportingLines = [];
  let escalationRule = "";

  lines.forEach(line => {
    const match = line.match(/^(?:step\s*)?(\d+)\s*[.:)\-]\s*(.+)$/i);
    if (match) {
      steps.push({
        number: steps.length + 1,
        instruction: match[2].trim(),
        expected_result: /\b(?:verify|confirm|test|check whether|ensure)\b/i.test(match[2])
          ? "Record the observed result before continuing."
          : "",
      });
      return;
    }
    if (/\b(?:contact|approach|escalat|oem|supervisor|support)\b/i.test(line)) {
      escalationRule = line;
      return;
    }
    supportingLines.push(line);
  });

  if (!steps.length) return null;
  const firstLine = supportingLines.shift() || "";
  const title = result?.fault_name || result?.clarification_fault_name ||
    (originalQuestion ? "Guided technical procedure" : firstLine.replace(/:\s*$/, "")) ||
    "Guided technical procedure";
  const summary = originalQuestion
    ? `Guidance for: ${originalQuestion}`
    : firstLine.replace(/:\s*$/, "");

  return {
    version: 1,
    answer_type: result?.is_fixed_fault ? "troubleshooting" : "procedure",
    title,
    summary,
    steps,
    safety_notices: [],
    tools: [],
    verification_checks: [],
    escalation_rule: escalationRule,
    sources: [],
    work_record: {
      eligible: true,
      auto_created: Boolean(result?.logbook_ser),
      logbook_ser: result?.logbook_ser || null,
      record_type: result?.is_fixed_fault ? "defect" : FAULT_WORDS.test(originalQuestion || "") ? "defect" : "maintenance",
      requires_technician_confirmation: true,
    },
    visual_guide: {
      eligible: false,
      mode: "not_mapped",
      reason: "Quest Visual Guide is available only for approved mapped procedures.",
    },
  };
}

// These are conservative client hints for an already approved guide. They
// contain no generated procedure and are used only if an older local server
// cannot yet answer /visual-guides/resolve during a rolling update.
const APPROVED_VISUAL_GUIDE_HINTS = [
  {
    faultId: "fault_001",
    matches(text) {
      return /\b(?:fsu|frequency synthesizer(?: unit)?)\b/i.test(text) &&
        /\b(?:pcr|scg|ecbu|losu|bite|rfou)\b/i.test(text);
    },
  },
];

async function resolveApprovedVisualGuide(result, originalQuestion = "") {
  if (result?.fault_id && result?.visual_guide_id) return result;
  const question = String(originalQuestion || result?.question_text || "").trim();
  const combinedText = `${question}\n${String(result?.response || "")}`;

  // The server is authoritative whenever this endpoint is present. A 404 is
  // expected only while an existing local server has not yet been restarted.
  if (question) {
    try {
      const response = await fetch(API_BASE + "/visual-guides/resolve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });
      if (response.ok) {
        const data = await response.json();
        if (data.success && data.available && data.fault_id && data.guide_id) {
          return {
            ...result,
            fault_id: data.fault_id,
            visual_guide_available: true,
            visual_guide_id: data.guide_id,
            visual_guide_title: data.title || "Visual Guide",
            visual_guide_step_count: data.step_count || 0,
          };
        }
      }
    } catch (_) {
      // Continue with the limited, approved local hint below.
    }
  }

  const hint = APPROVED_VISUAL_GUIDE_HINTS.find(candidate => candidate.matches(combinedText));
  if (!hint) return null;
  try {
    const response = await fetch(
      API_BASE + "/visual-guides/faults/" + encodeURIComponent(hint.faultId)
    );
    if (!response.ok) return null;
    const data = await response.json();
    const guide = data.guide;
    if (!data.success || !guide?.fault_id || !guide?.guide_id) return null;
    return {
      ...result,
      fault_id: guide.fault_id,
      visual_guide_available: true,
      visual_guide_id: guide.guide_id,
      visual_guide_title: guide.title || "Visual Guide",
      visual_guide_step_count: guide.total_steps || 0,
    };
  } catch (_) {
    return null;
  }
}

function canOfferVisualGuide(result) {
  const plan = result?.work_answer || {};
  return ["troubleshooting", "procedure"].includes(plan.answer_type) &&
    Array.isArray(plan.steps) && plan.steps.length > 0;
}

async function openAssistantWorkRecord(result) {
  const plan = result?.work_answer || {};
  const savedRecordSer = String(plan.work_record?.logbook_ser || result?.logbook_ser || "").trim();
  if (!plan.work_record?.eligible && !savedRecordSer) return;
  const canWrite = hasPermission("logbook.write");
  if (!canWrite) {
    alert("Your account can view this procedure, but cannot create Logbook records.");
    return;
  }

  showScreen("logbook");
  openLogbook();

  // Known-fault guidance already has a draft record. Open that exact record
  // so the technician captures actual work, parts and verification once --
  // never create a duplicate merely because they chose Record work.
  if (savedRecordSer) {
    for (let attempt = 0; attempt < 8; attempt += 1) {
      const entry = logbookEntriesCache.find(item => String(item.ser) === savedRecordSer);
      if (entry) {
        openLogbookEditForm(entry.ser);
        return;
      }
      await new Promise(resolve => window.setTimeout(resolve, 180));
      await loadLogbook({ silent: true, forceRender: true });
    }
    alert("The work record is still loading. Open Logbook and select the draft record to add the actual work completed.");
    return;
  }

  logbookEditingSer = null;
  logbookFormMode = "entry";
  clearLogbookForm();
  const today = new Date().toISOString().slice(0, 10);
  lbFormHeading.textContent = "Record technical work";
  lbFields.record_type.value = workRecordType(plan);
  lbFields.date_occurred.value = today;
  lbFields.defect.value = plan.title || "AI-assisted technical work";
  lbFields.cause.value = "";
  lbFields.action_taken.value = (Array.isArray(plan.steps) ? plan.steps : [])
    .map((step, index) => `${step.number || index + 1}. ${cleanAssistantText(step.instruction)}`)
    .join("\n");
  lbFields.remarks.value = "Work record awaiting technician inspection, actual work, parts used, and verification.";
  lbFields.work_status.value = "Draft — technician confirmation needed";
  lbFields.verification_result.value = "Not verified";
  lbFields.reported_by.value = currentUser?.username || "";
  lbFields.undertaken_by.value = currentUser?.username || "";
  openLogbookFormDialog();
  document.body.classList.add("logbook-form-open");
  lbFields.defect.focus();
}

function addBotMessage(result, originalQuestion = "") {
  const fallbackPlan = legacyTextToWorkAnswer(result, originalQuestion);
  const displayResult = result.work_answer?.answer_type
    ? result
    : fallbackPlan
      ? { ...result, work_answer: fallbackPlan }
      : result;
  let html = displayResult.work_answer?.answer_type
    ? formatWorkAnswerForChat(displayResult.work_answer, displayResult.response, result.related_resources)
    : displayResult.is_fixed_fault
      ? formatFixedFaultForChat(displayResult.response)
      : escapeHtml(result.response).replace(/\n/g, "<br>");
  const msgDiv = addMessage(html, "bot");
  appendRelatedResources(msgDiv, result);
  const actionPanel = document.createElement("div");
  actionPanel.className = "message-actions";
  msgDiv.appendChild(actionPanel);

  if (displayResult.clarification_required && displayResult.clarification_options?.length) {
    const clarificationRow = document.createElement("div");
    clarificationRow.className = "message-action-group clarification-action";
    displayResult.clarification_options.forEach(option => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "clarification-choice";
      button.textContent = option;
      button.title = `Use the ${option} maintenance procedure`;
      button.addEventListener("click", () => {
        questionInput.value = displayResult.clarification_fault_name
          ? `${displayResult.clarification_fault_name} for ${option}`
          : `${displayResult.clarification_question || ""} for ${option}`.trim();
        sendQuestion();
      });
      clarificationRow.appendChild(button);
    });
    actionPanel.appendChild(clarificationRow);
  }

  attachReadAloudControl(actionPanel, displayResult);
  if (displayResult.work_answer?.answer_type || displayResult.is_fixed_fault) appendAssistantFollowups(msgDiv);

  if (displayResult.logbook_ser || displayResult.work_answer?.work_record?.eligible) {
    const recordRow = document.createElement("div");
    recordRow.className = "message-action-group work-record-action";
    // A draft already in the Logbook is said so, and the button completes it.
    const draftSer = String(displayResult.logbook_ser || displayResult.work_answer?.work_record?.logbook_ser || "").trim();
    recordRow.innerHTML = draftSer
      ? `<button type="button" class="work-record-launch" title="Add the actual work, parts used and verification result to the draft">Complete work record</button><small class="assistant-message-note">Saved to Logbook as draft #${escapeHtml(draftSer)}</small>`
      : `<button type="button" class="work-record-launch" title="Record the actual work, parts used and verification result">Record work</button>`;
    actionPanel.appendChild(recordRow);
    recordRow.querySelector(".work-record-launch").addEventListener("click", () => { void openAssistantWorkRecord(displayResult); });
  }

  if (isSiteFeatureEnabled("feature_visual_guide") && canOfferVisualGuide(displayResult)) {
    const guideRow = document.createElement("div");
    guideRow.className = "message-action-group visual-guide-action";
    guideRow.innerHTML = `
      <button type="button" class="visual-guide-launch" title="Open this procedure on the connected Quest">Send to Visual Guide <span class="assistant-oculus-tag">OCULUS</span></button>
    `;
    actionPanel.appendChild(guideRow);
    const guideButton = guideRow.querySelector(".visual-guide-launch");
    guideButton.addEventListener("click", async () => {
      guideButton.disabled = true;
      guideButton.textContent = "CHECKING GUIDE...";
      const mappedResult = await resolveApprovedVisualGuide(
        displayResult, originalQuestion || displayResult.question_text || ""
      );
      guideButton.disabled = false;
      guideButton.innerHTML = 'Send to Visual Guide <span class="assistant-oculus-tag">OCULUS</span>';
      // A mapped fault supplies approved 3D metadata. When no mapping exists,
      // the technician can still send this already-structured Assistant plan
      // as a readable/narrated instruction-only Oculus guide.
      openVisualGuide(
        mappedResult || displayResult,
        originalQuestion || displayResult.question_text || "",
      );
    });
  }
  scrollAssistantToBottom();
  return msgDiv;
}

const ASSISTANT_FOLLOWUPS = [
  ["If it does not work", "What if this does not fix the problem?"],
  ["Circuit diagram", "Show me the circuit diagram"],
  ["Spare in stock", "Where can I find the spare in stock?"],
];
// One row of follow-ups, under the newest answer only: the same three chips
// repeated under every card added nothing and cluttered long conversations.
function appendAssistantFollowups(message) {
  chatLog.querySelectorAll(".assistant-followups").forEach(row => row.remove());
  const row = document.createElement("div");
  row.className = "assistant-followups";
  row.setAttribute("role", "group");
  row.setAttribute("aria-label", "Follow-up questions");
  row.innerHTML = ASSISTANT_FOLLOWUPS.map(([label, question]) => `<button type="button" data-assistant-prompt="${escapeHtml(question)}" data-assistant-followup>${escapeHtml(label)}</button>`).join("");
  row.querySelectorAll("button").forEach(button => { button.disabled = assistantBusy; });
  message.after(row);
}
chatLog.addEventListener("click", event => {
  const followup = event.target.closest("[data-assistant-followup]");
  if (followup && !followup.disabled) useAssistantPrompt(followup.dataset.assistantPrompt);
});

function setReadAloudReady(state, readyLabel = "Listen") {
  state.status = "ready";
  state.button.disabled = false;
  state.button.textContent = readyLabel;
  state.button.title = "Read this answer aloud";
  state.button.classList.remove("is-waiting");
  state.statusElement.textContent = "";
}

function attachReadAloudControl(actionPanel, result) {
  if (result.saved_history) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "read-aloud-btn";
    button.textContent = "Listen";
    actionPanel.appendChild(button);
    button.addEventListener("click", async () => {
      button.disabled = true;
      const generation = assistantConversationGeneration;
      try {
        const res = await fetch(API_BASE + "/tts/synthesize", {
          method: "POST", headers: { "Content-Type": "application/json", ...authHeaders() },
          body: JSON.stringify({ text: result.response.slice(0, 4000), language: result.language || "en" }),
        });
        const audio = await res.json();
        if (!res.ok || !audio.audio_base64) throw new Error("Audio unavailable");
        if (generation !== assistantConversationGeneration) return;
        button.remove();
        attachReadAloudControl(actionPanel, { ...result, saved_history: false, audio_base64: audio.audio_base64 });
      } catch (_) { button.title = "Audio unavailable. Try again."; }
      finally { button.disabled = false; }
    });
    return;
  }
  const row = document.createElement("div");
  row.className = "message-action-group read-aloud-row";
  row.innerHTML = `
    <button type="button" class="read-aloud-btn" title="Listen to this answer">Listen</button>
    <span class="read-aloud-status sr-only" aria-live="polite"></span>
  `;
  actionPanel.appendChild(row);

  const state = {
    jobId: result.audio_job_id || "",
    audioBase64: result.audio_base64 || "",
    audioChunks: [],
    generationComplete: !result.audio_pending,
    streamPlaybackStarted: false,
    streamDecodePending: false,
    status: "preparing",
    playWhenReady: false,
    button: row.querySelector(".read-aloud-btn"),
    statusElement: row.querySelector(".read-aloud-status"),
  };
  state.button.addEventListener("click", () => toggleReadAloud(state));

  if (state.audioBase64 && !result.audio_pending) {
    setReadAloudReady(state);
    return;
  }
  if (result.audio_pending && state.jobId) {
    readAloudJobs.set(state.jobId, state);
    pollReadAloudAudio(state, result.audio_chunks_delivered || 0);
    return;
  }
  state.status = "unavailable";
  state.button.disabled = true;
  state.button.textContent = "Listen";
  state.button.title = "Audio is unavailable";
  state.statusElement.textContent = "";
}

async function pollReadAloudAudio(state, initialChunkIndex = 0) {
  // Text is already visible while TTS runs. Polling is per reply, so asking a
  // new question never cancels audio generation for an earlier answer.
  let nextChunkIndex = initialChunkIndex;
  for (let attempt = 0; attempt < 400; attempt += 1) {
    await new Promise(resolve => setTimeout(resolve, 750));
    if (state.status === "unavailable" || state.status === "ready") return;
    try {
      const response = await fetch(
        API_BASE + "/tts/jobs/" + encodeURIComponent(state.jobId) + "?after=" + nextChunkIndex
      );
      if (!response.ok) {
        if (response.status === 404) break;
        continue;
      }
      const job = await response.json();
      if (Array.isArray(job.audio_chunks) && job.audio_chunks.length) {
        state.audioChunks.push(...job.audio_chunks);
        if (state.playWhenReady && !audioEl && !streamAudioSource) startStreamPlayback(state);
      }
      nextChunkIndex = Number.isInteger(job.next_chunk_index)
        ? job.next_chunk_index
        : nextChunkIndex;
      if (state.status !== "playing") state.button.textContent = "Listen";
      state.statusElement.textContent = "";
      if (job.status === "complete") {
        if (!job.audio_base64) throw new Error("TTS completed without audio");
        state.audioBase64 = job.audio_base64;
        state.generationComplete = true;
        readAloudJobs.delete(state.jobId);
        if (state.playWhenReady && state.audioChunks.length && !audioEl && !streamAudioSource) {
          startStreamPlayback(state);
        } else if (!state.streamPlaybackStarted) {
          const playWhenReady = state.playWhenReady;
          setReadAloudReady(state);
          if (playWhenReady) toggleReadAloud(state);
        }
        return;
      }
      if (job.status === "failed") {
        state.status = "unavailable";
        state.button.disabled = true;
        state.button.textContent = "Listen";
        state.button.title = "Audio is unavailable";
        state.statusElement.textContent = "";
        readAloudJobs.delete(state.jobId);
        return;
      }
    } catch (_) {
      // A transient connection interruption is retried on the next poll.
    }
  }
  state.status = "unavailable";
  state.button.disabled = true;
  state.button.textContent = "Listen";
  state.button.title = "Audio is unavailable";
  state.statusElement.textContent = "";
  readAloudJobs.delete(state.jobId);
}

function stopCurrentAudio() {
  if (streamAudioSource) {
    try { streamAudioSource.stop(); } catch (_) {}
    streamAudioSource = null;
  }
  if (audioEl) {
    audioEl.pause();
    audioEl.src = "";
    audioEl = null;
  }
  if (activeReadAloudState) {
    activeReadAloudState.playWhenReady = false;
    activeReadAloudState.audioChunks.length = 0;
    activeReadAloudState.button.classList.remove("is-waiting");
    activeReadAloudState.button.setAttribute("aria-pressed", "false");
    activeReadAloudState.status = "ready";
    activeReadAloudState.button.textContent = "Listen again";
    activeReadAloudState.statusElement.textContent = "PLAYBACK STOPPED";
    activeReadAloudState = null;
  }
}

async function startStreamPlayback(state) {
  if (
    !state.playWhenReady || audioEl || streamAudioSource ||
    state.streamDecodePending || !state.audioChunks.length
  ) return;
  activeReadAloudState = state;
  state.streamPlaybackStarted = true;
  state.status = "playing";
  state.button.classList.remove("is-waiting");
  state.button.textContent = "Stop";
  state.button.title = "Stop reading aloud";
  const chunk = state.audioChunks.shift();
  state.streamDecodePending = true;
  try {
    const binary = atob(chunk);
    const bytes = new Uint8Array(binary.length);
    for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
    const audioBuffer = await speechAudioContext.decodeAudioData(bytes.buffer);
    state.streamDecodePending = false;
    if (!state.playWhenReady) return;
    const source = speechAudioContext.createBufferSource();
    source.buffer = audioBuffer;
    source.connect(speechAudioContext.destination);
    streamAudioSource = source;
    source.onended = () => {
      if (streamAudioSource === source) streamAudioSource = null;
      if (!state.playWhenReady) return;
      if (state.audioChunks.length) {
        startStreamPlayback(state);
      } else if (state.generationComplete) {
        state.playWhenReady = false;
        state.status = "ready";
        state.button.textContent = "Listen again";
        state.button.title = "Read this answer aloud";
        state.button.setAttribute("aria-pressed", "false");
        if (activeReadAloudState === state) activeReadAloudState = null;
      }
    };
    source.start(0);
  } catch (err) {
    console.warn("Could not decode streamed audio:", err);
    streamAudioSource = null;
    state.streamDecodePending = false;
    if (state.audioChunks.length) {
      startStreamPlayback(state);
    }
  }
}

function toggleReadAloud(state) {
  if (activeReadAloudState === state && (audioEl || streamAudioSource || state.playWhenReady)) {
    stopCurrentAudio();
    return;
  }
  if (!state.audioBase64) {
    if (state.status === "unavailable") return;
    if (!speechAudioContext) {
      speechAudioContext = new (window.AudioContext || window.webkitAudioContext)();
    }
    speechAudioContext.resume().catch(() => {});
    state.playWhenReady = !state.playWhenReady;
    state.button.classList.toggle("is-waiting", state.playWhenReady);
    state.button.setAttribute("aria-pressed", String(state.playWhenReady));
    state.button.title = state.playWhenReady
      ? "Audio will play automatically when ready; click to cancel"
      : "Read aloud when audio is ready";
    if (state.playWhenReady && state.audioChunks.length) startStreamPlayback(state);
    return;
  }
  state.playWhenReady = false;
  state.button.classList.remove("is-waiting");
  state.button.setAttribute("aria-pressed", "false");
  stopCurrentAudio();
  activeReadAloudState = state;
  state.status = "playing";
  state.button.textContent = "Stop";
  state.statusElement.textContent = "READING ANSWER ALOUD...";
  audioEl = new Audio("data:audio/mpeg;base64," + state.audioBase64);
  audioEl.onended = () => {
    audioEl = null;
    state.status = "ready";
    state.button.textContent = "Listen again";
    state.statusElement.textContent = "PLAYBACK COMPLETE";
    if (activeReadAloudState === state) activeReadAloudState = null;
  };
  audioEl.onerror = () => {
    audioEl = null;
    state.status = "ready";
    state.button.textContent = "Try audio again";
    state.statusElement.textContent = "PLAYBACK ERROR";
    if (activeReadAloudState === state) activeReadAloudState = null;
  };
  audioEl.play().catch(err => {
    console.warn("Audio playback blocked:", err);
    audioEl = null;
    state.status = "ready";
    state.button.textContent = "Listen";
    state.statusElement.textContent = "CLICK AGAIN TO ALLOW AUDIO";
    if (activeReadAloudState === state) activeReadAloudState = null;
  });
}

async function acknowledgeLogbook(ser, resolved, ackRow) {
  ackRow.querySelectorAll("button").forEach(b => { b.disabled = true; });
  try {
    // /logbook/acknowledge is multipart/form-data (not JSON) since it also
    // accepts an optional raw video_file alongside resolved/ser.
    const formData = new FormData();
    formData.append("ser", ser);
    formData.append("resolved", resolved);
    // Whoever is logged in and clicking Resolved is presumably the one who
    // did (or oversaw) the fix -- auto-fill it so it's not left for an
    // admin to type in by hand later.
    if (resolved) formData.append("undertaken_by", currentUser.username);
    const res = await fetch(API_BASE + "/logbook/acknowledge", {
      method: "POST",
      headers: authHeaders(),
      body: formData,
    });
    const data = await res.json();
    ackRow.innerHTML = data.success
      ? `<span class="ack-done">${resolved ? "RESOLUTION REPORTED — COMPLETE THE LOGBOOK RECORD" : "MARKED NOT RESOLVED"}</span>`
      : `<span class="ack-label">${escapeHtml(data.message || "Failed to update logbook")}</span>`;
  } catch (err) {
    ackRow.innerHTML = `<span class="ack-label">Connection error: ${escapeHtml(err.message)}</span>`;
  }
}

function setBusy(isBusy) {
  assistantBusy = isBusy;
  syncAssistantComposer();
  micBtn.disabled = isBusy && !(mediaRecorder && mediaRecorder.state === "recording");
  if (assistantNewChatBtn) assistantNewChatBtn.disabled = isBusy;
  document.querySelectorAll("[data-conversation-id], [data-delete-id], [data-assistant-prompt]").forEach(button => { button.disabled = isBusy; });
}

function getPreferredAudioMimeType() {
  const candidates = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/mp4",
    "audio/ogg;codecs=opus",
  ];
  return candidates.find(type => MediaRecorder.isTypeSupported(type)) || "";
}

function filenameForMimeType(mimeType) {
  if (mimeType.includes("mp4")) return "question.m4a";
  if (mimeType.includes("ogg")) return "question.ogg";
  return "question.webm";
}

function setMicButtonLabel(label) {
  const text = micBtn.querySelector(".mic-label");
  if (text) text.textContent = label;
  else micBtn.textContent = label;
}

function setVoiceStatus(text) {
  voiceStatus.textContent = text || "";
}

function preferredMicrophone(devices) {
  const savedId = localStorage.getItem("selectedMicrophoneId");
  if (savedId && devices.some(device => device.deviceId === savedId)) {
    return savedId;
  }
  const physical = devices.find(device =>
    !/(oculus|virtual|stereo mix)/i.test(device.label) &&
    /(microphone|headset|air buds|airpods|mic)/i.test(device.label)
  );
  return (physical || devices[0] || {}).deviceId || "";
}

async function refreshMicrophoneDevices(requestPermission = false) {
  if (!navigator.mediaDevices?.enumerateDevices) {
    micDeviceSelect.innerHTML = '<option value="">MICROPHONE NOT SUPPORTED</option>';
    if (micSetupBtn) micSetupBtn.disabled = true;
    return;
  }

  // Device labels are hidden until microphone permission has been granted.
  if (requestPermission) {
    const permissionStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    permissionStream.getTracks().forEach(track => track.stop());
  }

  const devices = (await navigator.mediaDevices.enumerateDevices())
    .filter(device => device.kind === "audioinput");
  const selectedId = preferredMicrophone(devices);
  micDeviceSelect.innerHTML = devices.length
    ? devices.map((device, index) => {
        const label = device.label || `Microphone ${index + 1}`;
        return `<option value="${escapeHtml(device.deviceId)}">${escapeHtml(label)}</option>`;
      }).join("")
    : `<option value="">${requestPermission ? "NO MICROPHONE FOUND" : "ENABLE MICROPHONE TO LIST INPUTS"}</option>`;
  micDeviceSelect.value = selectedId;
  if (selectedId) localStorage.setItem("selectedMicrophoneId", selectedId);
  if (micSetupBtn) {
    micSetupBtn.disabled = false;
    micSetupBtn.textContent = devices.length ? "REFRESH MIC" : "SET UP MIC";
  }
  microphonesInitialized = devices.length > 0;
}

async function setupMicrophoneInputs() {
  if (micSetupBtn) {
    micSetupBtn.disabled = true;
    micSetupBtn.textContent = "CHECKING...";
  }
  try {
    await refreshMicrophoneDevices(true);
    if (micDeviceSelect.value) {
      const label = micDeviceSelect.options[micDeviceSelect.selectedIndex]?.text || "microphone";
      setVoiceStatus(`MICROPHONE READY — ${label}`);
    } else {
      setVoiceStatus("NO MICROPHONE FOUND — check the device and try again.");
    }
  } catch (err) {
    setVoiceStatus(`MICROPHONE ACCESS NEEDED — ${err.message || "allow access and try again"}`);
    if (micSetupBtn) {
      micSetupBtn.disabled = false;
      micSetupBtn.textContent = "SET UP MIC";
    }
  }
}

function cleanupRecordingAudio() {
  if (recordingLevelTimer) clearInterval(recordingLevelTimer);
  recordingLevelTimer = null;
  if (recordingStream) recordingStream.getTracks().forEach(track => track.stop());
  if (recorderOutputStream && recorderOutputStream !== recordingStream) {
    recorderOutputStream.getTracks().forEach(track => track.stop());
  }
  if (recordingAudioContext) recordingAudioContext.close().catch(() => {});
  recordingStream = null;
  recorderOutputStream = null;
  recordingAudioContext = null;
}

async function sendAudioBlob(audioBlob, filename) {
  if (assistantBusy) return;
  const conversationGeneration = assistantConversationGeneration;
  if (!audioBlob || audioBlob.size === 0) {
    addMessage("NO AUDIO WAS RECORDED", "bot error");
    return;
  }
  stopCurrentAudio();
  setBusy(true);
  const thinkingMsg = addThinkingMessage("Listening and preparing guidance");

  try {
    await ensureAssistantConversation();
    if (conversationGeneration !== assistantConversationGeneration) return;
    const formData = new FormData();
    formData.append("audio_file", audioBlob, filename);
    if (currentUser) formData.append("username", currentUser.username);
    formData.append("defer_audio", "true");
    formData.append("conversation_id", assistantConversationId);

    const res = await fetch(API_BASE + "/ask_audio", {
      method: "POST",
      headers: authHeaders(),
      body: formData,
    });

    thinkingMsg.remove();
    if (conversationGeneration !== assistantConversationGeneration) return;
    if (handleUnauthorized(res)) return;

    if (!res.ok) {
      let detail = `SERVER ERROR (${res.status})`;
      try {
        const errorBody = await res.json();
        if (errorBody.detail) detail += `: ${errorBody.detail}`;
      } catch (_) {}
      addMessage(detail, "bot error");
      return;
    }

    const result = await res.json();
    if (conversationGeneration !== assistantConversationGeneration) return;
    if (result.conversation_id) assistantConversationId = result.conversation_id;
    const recognizedQuestion = result.question_text || "VOICE QUESTION";
    addUserMessage(recognizedQuestion);
    addBotMessage(result, recognizedQuestion);
    rememberActiveConversation();
    document.getElementById("assistant-conversation-title").textContent = assistantHistory.find(item => item.id === assistantConversationId)?.title || recognizedQuestion.slice(0, 64);
    void loadConversationHistory();
  } catch (err) {
    thinkingMsg.remove();
    if (conversationGeneration !== assistantConversationGeneration) return;
    addMessage("CONNECTION ERROR: " + escapeHtml(err.message), "bot error");
  } finally {
    if (conversationGeneration !== assistantConversationGeneration) return;
    setBusy(false);
    setVoiceStatus("");
    questionInput.focus();
  }
}

async function toggleRecording() {
  const conversationGeneration = assistantConversationGeneration;
  if (mediaRecorder && mediaRecorder.state === "recording") {
    mediaRecorder.stop();
    return;
  }

  if (!navigator.mediaDevices || !window.MediaRecorder) {
    addMessage("VOICE INPUT IS NOT SUPPORTED IN THIS BROWSER", "bot error");
    return;
  }

  try {
    if (!microphonesInitialized) {
      await refreshMicrophoneDevices(true);
    }
    if (conversationGeneration !== assistantConversationGeneration) return;
    const selectedDeviceId = micDeviceSelect.value;
    const selectedDeviceLabel = micDeviceSelect.options[micDeviceSelect.selectedIndex]?.text || "microphone";
    if (!selectedDeviceId) {
      throw new Error("No microphone input is available");
    }
    recordingStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        deviceId: { exact: selectedDeviceId },
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: false,
        autoGainControl: true,
      },
    });
    if (conversationGeneration !== assistantConversationGeneration) {
      cleanupRecordingAudio();
      return;
    }
    recordedChunks = [];
    recordingMaxRms = 0;

    // Route microphone audio through a modest gain stage and track its level.
    // MediaRecorder otherwise accepts a duration-valid file containing silence.
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    recorderOutputStream = recordingStream;
    if (AudioContextClass) {
      recordingAudioContext = new AudioContextClass();
      await recordingAudioContext.resume();
      if (conversationGeneration !== assistantConversationGeneration) {
        cleanupRecordingAudio();
        return;
      }
      const source = recordingAudioContext.createMediaStreamSource(recordingStream);
      const gain = recordingAudioContext.createGain();
      const analyser = recordingAudioContext.createAnalyser();
      const destination = recordingAudioContext.createMediaStreamDestination();
      gain.gain.value = 3.0;
      analyser.fftSize = 1024;
      source.connect(gain);
      gain.connect(analyser);
      analyser.connect(destination);
      recorderOutputStream = destination.stream;

      const samples = new Float32Array(analyser.fftSize);
      recordingLevelTimer = setInterval(() => {
        analyser.getFloatTimeDomainData(samples);
        let sumSquares = 0;
        for (const sample of samples) sumSquares += sample * sample;
        const rms = Math.sqrt(sumSquares / samples.length);
        recordingMaxRms = Math.max(recordingMaxRms, rms);
        const level = Math.min(100, Math.round(rms * 500));
        setVoiceStatus(`RECORDING — ${selectedDeviceLabel} — LEVEL ${level}% — CLICK STOP TO SEND`);
      }, 100);
    }

    const mimeType = getPreferredAudioMimeType();
    const recorderOptions = mimeType ? { mimeType, audioBitsPerSecond: 64000 } : undefined;
    mediaRecorder = new MediaRecorder(recorderOutputStream, recorderOptions);

    mediaRecorder.addEventListener("dataavailable", event => {
      if (event.data && event.data.size > 0) {
        recordedChunks.push(event.data);
      }
    });

    mediaRecorder.addEventListener("stop", () => {
      const finalMimeType = mediaRecorder.mimeType || mimeType || "audio/webm";
      const audioBlob = new Blob(recordedChunks, { type: finalMimeType });
      const filename = filenameForMimeType(finalMimeType);
      const maxRms = recordingMaxRms;
      const discardRecording = discardRecordingOnStop;
      discardRecordingOnStop = false;
      cleanupRecordingAudio();
      mediaRecorder = null;
      micBtn.classList.remove("recording");
      setMicButtonLabel("Mic");
      micBtn.setAttribute("aria-pressed", "false");
      if (discardRecording) return;
      if (maxRms < 0.001) {
        setVoiceStatus("");
        addMessage(
          `NO SOUND FROM ${selectedDeviceLabel.toUpperCase()}. SELECT ANOTHER MICROPHONE OR CHECK THAT IT IS NOT MUTED.`,
          "bot error"
        );
        return;
      }
      setVoiceStatus("UPLOADING VOICE QUERY...");
      sendAudioBlob(audioBlob, filename);
    });

    mediaRecorder.start(250);
    micBtn.classList.add("recording");
    setMicButtonLabel("Stop");
    micBtn.setAttribute("aria-pressed", "true");
    setVoiceStatus("RECORDING — click STOP to send your question.");
  } catch (err) {
    cleanupRecordingAudio();
    mediaRecorder = null;
    micBtn.classList.remove("recording");
    setMicButtonLabel("Mic");
    micBtn.setAttribute("aria-pressed", "false");
    setVoiceStatus("");
    addMessage("MICROPHONE ERROR: " + escapeHtml(err.message), "bot error");
  }
}
function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

async function sendQuestion() {
  if (assistantBusy || mediaRecorder?.state === "recording") return;
  const question = questionInput.value.trim();
  if (!question) return;

  const conversationGeneration = assistantConversationGeneration;
  stopCurrentAudio();
  stampAssistantMessage(addUserMessage(question));
  questionInput.value = "";
  syncAssistantComposer();
  setBusy(true);
  const thinkingMsg = addThinkingMessage("NAVIKA is checking the technical knowledge base");

  try {
    await ensureAssistantConversation();
    if (conversationGeneration !== assistantConversationGeneration) return;
    const res = await fetch(API_BASE + "/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({
        question,
        username: currentUser ? currentUser.username : null,
        defer_audio: true,
        conversation_id: assistantConversationId,
      }),
    });

    thinkingMsg.remove();
    if (conversationGeneration !== assistantConversationGeneration) return;
    if (handleUnauthorized(res)) return;

    if (!res.ok) {
      addMessage(`SERVER ERROR (${res.status})`, "bot error");
      return;
    }

    const result = await res.json();
    if (conversationGeneration !== assistantConversationGeneration) return;
    if (result.conversation_id) assistantConversationId = result.conversation_id;
    stampAssistantMessage(addBotMessage(result, question));
    rememberActiveConversation();
    document.getElementById("assistant-conversation-title").textContent = question.slice(0, 64);
    void loadConversationHistory();
  } catch (err) {
    thinkingMsg.remove();
    if (conversationGeneration !== assistantConversationGeneration) return;
    addMessage("CONNECTION ERROR: " + escapeHtml(err.message), "bot error");
  } finally {
    if (conversationGeneration !== assistantConversationGeneration) return;
    setBusy(false);
    questionInput.focus();
  }
}

sendBtn.addEventListener("click", sendQuestion);
micBtn.addEventListener("click", toggleRecording);
micSetupBtn?.addEventListener("click", () => { void setupMicrophoneInputs(); });
assistantNewChatBtn?.addEventListener("click", resetAssistantConversation);
document.getElementById("assistant-history-refresh").addEventListener("click", () => { void loadConversationHistory(); });
document.getElementById("assistant-history-viewer-back").addEventListener("click", () => {
  closeHistoryViewer();
  updateHistoryStatus();
  document.querySelector("#assistant-history-list [data-conversation-id]")?.focus();
});
document.getElementById("assistant-history-viewer-delete").addEventListener("click", () => {
  if (assistantViewing) askToDeleteConversation(assistantViewing);
});
document.getElementById("assistant-history-toggle").addEventListener("click", openAssistantHistory);
document.getElementById("assistant-history-close").addEventListener("click", () => {
  closeAssistantHistory();
  document.getElementById("assistant-history-toggle").focus();
});
document.getElementById("assistant-history-drawer").addEventListener("close", () => {
  document.getElementById("assistant-history-toggle").setAttribute("aria-expanded", "false");
});
document.getElementById("assistant-history-drawer").addEventListener("click", event => {
  if (event.target !== event.currentTarget) return;
  const bounds = event.currentTarget.getBoundingClientRect();
  if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) closeAssistantHistory();
});
const ASSISTANT_OPTIONS_KEY = "navika_assistant_options";
function applyAssistantOptions() {
  let options = {};
  try { options = JSON.parse(localStorage.getItem(ASSISTANT_OPTIONS_KEY) || "{}"); } catch (_) {}
  const videos = options.videos !== false;
  const guide = options.guide !== false;
  document.getElementById("assistant-option-videos").checked = videos;
  document.getElementById("assistant-option-guide").checked = guide;
  app.classList.toggle("assistant-hide-videos", !videos);
  app.classList.toggle("assistant-hide-guide", !guide);
}
["assistant-option-videos", "assistant-option-guide"].forEach(id => {
  document.getElementById(id).addEventListener("change", () => {
    const options = {
      videos: document.getElementById("assistant-option-videos").checked,
      guide: document.getElementById("assistant-option-guide").checked,
    };
    try { localStorage.setItem(ASSISTANT_OPTIONS_KEY, JSON.stringify(options)); } catch (_) {}
    applyAssistantOptions();
  });
});
applyAssistantOptions();
// The Options panel closes on Escape or a click outside the composer.
document.addEventListener("click", event => {
  const settings = document.getElementById("assistant-voice-settings");
  if (!settings.hidden && !event.target.closest(".assistant-composer")) {
    settings.hidden = true;
    document.getElementById("assistant-voice-toggle").setAttribute("aria-expanded", "false");
  }
});
document.addEventListener("keydown", event => {
  const settings = document.getElementById("assistant-voice-settings");
  if (event.key === "Escape" && !settings.hidden) {
    settings.hidden = true;
    document.getElementById("assistant-voice-toggle").setAttribute("aria-expanded", "false");
  }
});
document.getElementById("assistant-voice-toggle").addEventListener("click", () => {
  const settings = document.getElementById("assistant-voice-settings");
  settings.hidden = !settings.hidden;
  document.getElementById("assistant-voice-toggle").setAttribute("aria-expanded", String(!settings.hidden));
});
document.getElementById("assistant-history-search").addEventListener("input", renderConversationHistory);
document.getElementById("assistant-delete-cancel").addEventListener("click", () => document.getElementById("assistant-delete-dialog").close());
document.getElementById("assistant-delete-confirm").addEventListener("click", async () => {
  if (!assistantDeleteTarget) return;
  const target = assistantDeleteTarget;
  const generation = assistantConversationGeneration;
  const button = document.getElementById("assistant-delete-confirm");
  button.disabled = true;
  document.getElementById("assistant-delete-cancel").disabled = true;
  try {
    // Another user's conversation goes through the Super Admin route.
    await conversationRequest((target.owner ? "/all/" : "/") + encodeURIComponent(target.id), { method: "DELETE" });
    if (generation !== assistantConversationGeneration) return;
    document.getElementById("assistant-delete-dialog").close();
    if (target.owner) {
      if (assistantViewing?.id === target.id) closeHistoryViewer();
      void loadConversationHistory();
      return;
    }
    assistantHistory = assistantHistory.filter(item => item.id !== target.id);
    if (assistantConversationId === target.id) {
      clearUserScopedClientState({ clearCaches: false });
      rememberActiveConversation();
    }
    renderConversationHistory();
    void loadConversationHistory();
  } catch (err) {
    if (generation === assistantConversationGeneration) document.getElementById("assistant-delete-error").textContent = err.message;
  } finally {
    button.disabled = false;
    document.getElementById("assistant-delete-cancel").disabled = false;
  }
});
document.querySelectorAll("[data-assistant-prompt]").forEach(button => {
  button.addEventListener("click", () => useAssistantPrompt(button.dataset.assistantPrompt || ""));
});
micDeviceSelect.addEventListener("change", () => {
  if (micDeviceSelect.value) {
    localStorage.setItem("selectedMicrophoneId", micDeviceSelect.value);
  }
});
if (navigator.mediaDevices?.addEventListener) {
  navigator.mediaDevices.addEventListener("devicechange", () => {
    refreshMicrophoneDevices(false).catch(() => {});
  });
}
// Enter sends; Shift+Enter starts a new line. The box grows with the text.
function syncAssistantComposer() {
  sendBtn.disabled = assistantBusy || !questionInput.value.trim();
  questionInput.style.height = "auto";
  questionInput.style.height = `${Math.min(questionInput.scrollHeight, 140)}px`;
}
questionInput.addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    sendQuestion();
  }
});
questionInput.addEventListener("input", syncAssistantComposer);
syncAssistantComposer();

async function checkHealth() {
  try {
    const res = await fetch(API_BASE + "/health");
    const data = await res.json();
    healthStatus.textContent =
      `ONLINE — ${data.chunks_in_db} CHUNKS INDEXED — ${data.faults_loaded} FAULT PROCEDURES LOADED`;
    healthStatus.textContent = "NAVIKA ONLINE • READY TO ASSIST";
  } catch (e) {
    healthStatus.textContent = "OFFLINE — COULD NOT REACH BACKEND";
  }
}

async function refreshUsbStatus() {
  if (!currentUser?.token) return null;
  try {
    const response = await fetch(API_BASE + "/usb/bridge/status", { cache: "no-store" });
    if (!response.ok) throw new Error("USB status unavailable");
    const status = await response.json();
    sideUsbStatus.classList.toggle("connected", Boolean(status.connected));
    sideUsbStatus.classList.remove("error");
    sideUsbStatusText.textContent = status.connected
      ? `${status.device_name || status.device_id || "QUEST"} CONNECTED`
      : "NOT CONNECTED";
    sideUsbStatus.title = status.connected
      ? "Quest connected by USB. Casting, Assistant, and validation use this cable."
      : "Open Screen Cast and connect the Quest USB data cable.";
    return status;
  } catch (_) {
    sideUsbStatus.classList.remove("connected");
    sideUsbStatus.classList.add("error");
    sideUsbStatusText.textContent = "STATUS UNAVAILABLE";
    return null;
  }
}

function startUsbStatusPolling() {
  if (!currentUser?.token) return;
  if (usbStatusTimer) return;
  refreshUsbStatus();
  usbStatusTimer = setInterval(refreshUsbStatus, USB_STATUS_POLL_INTERVAL_MS);
}

// Display the server clock consistently across offline clients.
const authServerClock = document.getElementById("auth-server-clock");
let authClockTimer = null;
let authClockMisses = 0;

async function tickAuthServerClock() {
  if (!authServerClock) return;
  try {
    const res = await fetch(API_BASE + "/server-time", { cache: "no-store" });
    if (!res.ok) throw new Error("server-time unavailable");
    const data = await res.json();
    authClockMisses = 0;
    authServerClock.textContent = data.time || "--:--:--";
    const dateEl = document.getElementById("auth-server-date");
    if (dateEl) dateEl.textContent = data.date || "";
    authServerClock.classList.remove("auth-server-clock--stale");
  } catch (_) {
    // A single dropped request just leaves the last-known reading on
    // screen; only a run of misses is worth flagging, since briefly
    // showing a second-old time is harmless but flickering an error on
    // every network hiccup would not be.
    authClockMisses += 1;
    if (authClockMisses >= 3) authServerClock.classList.add("auth-server-clock--stale");
  }
}

function startAuthServerClock() {
  if (authClockTimer) return;
  authClockMisses = 0;
  tickAuthServerClock();
  authClockTimer = setInterval(tickAuthServerClock, 1000);
}

function stopAuthServerClock() {
  if (!authClockTimer) return;
  clearInterval(authClockTimer);
  authClockTimer = null;
}

function stopUsbStatusPolling() {
  if (!usbStatusTimer) return;
  clearInterval(usbStatusTimer);
  usbStatusTimer = null;
}

let validationQuestSessions = [];
const allowLocalValidationFallback =
  new URLSearchParams(window.location.search).get("validation_local") === "1";

function stopValidationCamera() {
  if (validationCameraStream) {
    validationCameraStream.getTracks().forEach(track => track.stop());
    validationCameraStream = null;
  }
  validationCameraVideo.srcObject = null;
  validationCaptureBtn.disabled = true;
}

function stopValidationPolling() {
  if (validationPollTimer) clearInterval(validationPollTimer);
  validationPollTimer = null;
}

function setValidationEvidence(blob) {
  validationEvidenceBlob = blob;
  validationSubmitBtn.disabled = !blob || !activeValidationSession || activeValidationSession.status !== "active";
  if (!blob) {
    validationEvidencePreview.style.display = "none";
    validationCameraVideo.style.display = "block";
    return;
  }
  validationEvidencePreview.src = URL.createObjectURL(blob);
  validationEvidencePreview.style.display = "block";
  validationCameraVideo.style.display = "none";
}

function configureValidationEvidenceMode(remoteQuest) {
  const remote = Boolean(remoteQuest);
  validationEvidenceHeading.textContent = remote ? "Quest Camera Evidence" : "Local POC Camera Evidence";
  validationRemoteCamera.style.display = remote ? "block" : "none";
  validationLocalCameraActions.style.display = remote ? "none" : "flex";
  validationRemoteStatus.style.display = remote ? "block" : "none";
  validationRemoteStatus.className = "validation-result";
  validationRemoteStatus.style.display = remote ? "block" : "none";
  validationRemoteStatus.textContent = remote
    ? "WAITING FOR QUEST — Evidence will arrive through the wired USB validation session."
    : "";
  validationCameraVideo.style.display = remote ? "none" : "block";
  validationEvidencePreview.style.display = "none";
  document.querySelector("#validation-screen .validation-camera-guide").style.display = remote ? "none" : "block";
  if (remote) {
    stopValidationCamera();
    setValidationEvidence(null);
  }
}

async function openValidationMode(result) {
  if (!isSiteFeatureEnabled("feature_validation_mode")) {
    showFeatureDisabledNotice("feature_validation_mode");
    return;
  }
  pendingValidationContext = {
    fault_id: result.fault_id,
    workflow_id: result.validation_workflow_id,
  };
  activeValidationSession = null;
  setValidationEvidence(null);
  validationResult.className = "validation-result";
  validationResult.textContent = "";
  validationActiveArea.style.display = "none";
  validationSetupPanel.style.display = "block";
  validationSetupMessage.textContent = "";
  showScreen("validation");
  try {
    const [workflowResponse, sessionsResponse] = await Promise.all([
      fetch(API_BASE + "/validation/workflows/" + encodeURIComponent(result.validation_workflow_id)),
      fetch(API_BASE + "/visual/sessions"),
    ]);
    const workflowData = await workflowResponse.json();
    const sessionsData = await sessionsResponse.json();
    if (!workflowResponse.ok) throw new Error(workflowData.detail || "Workflow unavailable");
    validationWorkflowSummary.textContent =
      `${workflowData.workflow.fault_name} — ${workflowData.workflow.steps.length} guided actions. ` +
      "Select the USB-connected Quest that will capture and return evidence through the wired bridge.";
    validationQuestSessions = Array.isArray(sessionsData.sessions) ? sessionsData.sessions : [];
    validationDeviceSelect.innerHTML = validationQuestSessions.length ? `
      ${validationQuestSessions.map((session, index) => `
        <option value="${index}">${escapeHtml(session.device_id)} — ${escapeHtml(session.transport || "CONNECTED")}${session.machine_id ? ` — ${escapeHtml(session.machine_id)}` : ""}</option>
      `).join("")}
      ${allowLocalValidationFallback ? '<option value="local">LOCAL BROWSER CAMERA — DEVELOPMENT FALLBACK</option>' : ""}
    ` : `
      <option value="" disabled selected>NO ACTIVE QUEST FOUND</option>
      ${allowLocalValidationFallback ? '<option value="local">LOCAL BROWSER CAMERA — DEVELOPMENT FALLBACK</option>' : ""}
    `;
    if (!validationQuestSessions.length && allowLocalValidationFallback) {
      validationDeviceSelect.value = "local";
    }
    validationStartBtn.disabled = validationQuestSessions.length === 0 && !allowLocalValidationFallback;
    validationSetupMessage.className = validationQuestSessions.length ? "auth-message success" : "auth-message error";
    validationSetupMessage.textContent = validationQuestSessions.length
      ? `${validationQuestSessions.length} wired USB Quest session${validationQuestSessions.length === 1 ? "" : "s"} available.`
      : "No active USB Quest session was found. Open Screen Cast, connect the USB data cable, launch the standalone Quest APK, and keep Unity event polling active.";
  } catch (err) {
    validationSetupMessage.className = "auth-message error";
    validationSetupMessage.textContent = err.message;
  }
}

function renderValidationState(session) {
  activeValidationSession = session;
  validationSetupPanel.style.display = "none";
  validationActiveArea.style.display = "grid";
  const total = session.total_steps || 4;
  const completed = Array.isArray(session.completed_steps) ? session.completed_steps.length : 0;
  validationFaultLabel.textContent = `FAULT: ${session.workflow_title || session.fault_id}`;
  validationSubsystemLabel.textContent = `SUBSYSTEM: ${session.subsystem || "TRAINING MODE"}`;
  validationSessionStatus.textContent = `STATUS: ${String(session.status || "").toUpperCase()}`;
  validationStepCount.textContent = session.status === "completed"
    ? `COMPLETED: ${completed} OF ${total}`
    : `STEP: ${session.current_step} OF ${total}`;
  validationProgressFill.style.width = `${Math.round((completed / total) * 100)}%`;
  validationPauseBtn.style.display = session.status === "active" ? "inline-block" : "none";
  validationResumeBtn.style.display = session.status === "paused" ? "inline-block" : "none";
  validationSubmitBtn.disabled = !validationEvidenceBlob || session.status !== "active";
  validationCaptureBtn.disabled = !validationCameraStream || session.status !== "active";

  if (session.status === "completed") {
    validationStepTitle.textContent = "VALIDATION COMPLETED";
    validationStepInstruction.textContent = "Radar maintenance validation completed successfully. All four simulated actions have been verified.";
    validationCameraGuidance.textContent = "The complete evidence and decision history has been saved locally.";
    validationAnimation.textContent = "4 OF 4 ACTIONS VERIFIED";
    validationResult.className = "validation-result passed";
    validationResult.textContent = "ACTION WORKFLOW VERIFIED";
    stopValidationCamera();
    stopValidationPolling();
  } else {
    const step = session.current_step_data || {};
    validationStepTitle.textContent = step.title || `Step ${session.current_step}`;
    validationStepInstruction.textContent = step.instruction || "";
    validationCameraGuidance.textContent = step.camera_guidance || "";
    validationAnimation.innerHTML = `
      <div><small>QUEST ANIMATION</small><br>${escapeHtml(step.animation_id || "NO ANIMATION")}</div>
    `;
  }
  const attempts = Array.isArray(session.attempts) ? [...session.attempts].reverse() : [];
  validationHistory.innerHTML = attempts.length ? attempts.map(attempt => `
    <div class="validation-history-row">
      <b>STEP ${attempt.step_number} — ${escapeHtml(String(attempt.status).toUpperCase())}</b>
      · ${Math.round(Number(attempt.confidence || 0) * 100)}%
      · ${escapeHtml(attempt.metrics?.model || attempt.model || "YOLO-WORLD")}<br>
      ${escapeHtml(attempt.message || "")}
    </div>
  `).join("") : `<div class="validation-history-row">No evidence submitted yet.</div>`;
}

async function refreshValidationState() {
  if (!activeValidationSession) return;
  try {
    const res = await fetch(
      API_BASE + "/validation/sessions/" +
      encodeURIComponent(activeValidationSession.validation_session_id)
    );
    if (!res.ok) return;
    const data = await res.json();
    const oldAttemptCount = activeValidationSession.attempts?.length || 0;
    renderValidationState(data);
    if ((data.attempts?.length || 0) > oldAttemptCount) {
      const latest = data.attempts[data.attempts.length - 1];
      validationResult.className = "validation-result " + latest.status;
      validationResult.textContent =
        `${latest.status === "passed" ? "ACTION VERIFIED" : latest.status === "failed" ? "ACTION NOT VERIFIED" : "EVIDENCE INCONCLUSIVE"} — ${latest.message}`;
      if (latest.status === "passed") setValidationEvidence(null);
    }
  } catch (_) {}
}

validationStartBtn.addEventListener("click", async () => {
  if (!pendingValidationContext) return;
  const selectedIndex = validationDeviceSelect.value;
  const selected = /^\d+$/.test(selectedIndex) ? validationQuestSessions[Number(selectedIndex)] : null;
  if (!selected && selectedIndex !== "local") {
    validationSetupMessage.className = "auth-message error";
    validationSetupMessage.textContent = "Select an active Quest before starting validation.";
    return;
  }
  validationStartBtn.disabled = true;
  validationSetupMessage.textContent = "";
  try {
    const res = await fetch(API_BASE + "/validation/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        fault_id: pendingValidationContext.fault_id,
        workflow_id: pendingValidationContext.workflow_id,
        started_by: currentUser?.username || "",
        device_id: selected?.device_id || "local-browser",
        visual_session_id: selected?.session_id || "",
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not start validation");
    configureValidationEvidenceMode(Boolean(selected));
    renderValidationState(data);
    stopValidationPolling();
    validationPollTimer = setInterval(refreshValidationState, 1500);
  } catch (err) {
    validationSetupMessage.className = "auth-message error";
    validationSetupMessage.textContent = err.message;
  } finally {
    validationStartBtn.disabled = false;
  }
});

validationCameraBtn.addEventListener("click", async () => {
  try {
    stopValidationCamera();
    validationCameraStream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 960 } },
      audio: false,
    });
    validationCameraVideo.srcObject = validationCameraStream;
    validationCameraVideo.style.display = "block";
    validationEvidencePreview.style.display = "none";
    validationCaptureBtn.disabled = activeValidationSession?.status !== "active";
    validationCameraBtn.textContent = "CAMERA READY";
  } catch (err) {
    validationResult.className = "validation-result processing_error";
    validationResult.textContent = "LOCAL BROWSER CAMERA UNAVAILABLE — " + err.message;
  }
});

validationCaptureBtn.addEventListener("click", () => {
  const width = validationCameraVideo.videoWidth;
  const height = validationCameraVideo.videoHeight;
  if (!width || !height) return;
  validationCameraCanvas.width = width;
  validationCameraCanvas.height = height;
  validationCameraCanvas.getContext("2d").drawImage(validationCameraVideo, 0, 0, width, height);
  validationCameraCanvas.toBlob(blob => setValidationEvidence(blob), "image/jpeg", 0.88);
});

validationFileBtn.addEventListener("click", () => validationFileInput.click());
validationFileInput.addEventListener("change", () => {
  const file = validationFileInput.files?.[0];
  if (file) setValidationEvidence(file);
});

validationSubmitBtn.addEventListener("click", async () => {
  if (!validationEvidenceBlob || !activeValidationSession) return;
  validationSubmitBtn.disabled = true;
  validationResult.className = "validation-result";
  validationResult.style.display = "block";
  validationResult.textContent = "VALIDATING CAMERA EVIDENCE...";
  const form = new FormData();
  form.append("step_number", String(activeValidationSession.current_step));
  form.append("device_id", activeValidationSession.device_id || "local-browser");
  form.append("visual_session_id", activeValidationSession.visual_session_id || "");
  form.append("captured_at_utc", new Date().toISOString());
  form.append("camera_id", "browser-camera");
  form.append("image_file", validationEvidenceBlob, "validation-evidence.jpg");
  try {
    const res = await fetch(
      API_BASE + "/validation/sessions/" +
      encodeURIComponent(activeValidationSession.validation_session_id) + "/evidence",
      { method: "POST", body: form }
    );
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Evidence validation failed");
    const result = data.result;
    validationResult.className = "validation-result " + result.status;
    validationResult.textContent =
      `${result.status === "passed" ? "ACTION VERIFIED" : result.status === "failed" ? "ACTION NOT VERIFIED" : "EVIDENCE INCONCLUSIVE"} — ${result.message}`;
    if (result.status === "passed") setValidationEvidence(null);
    renderValidationState(data.session);
  } catch (err) {
    validationResult.className = "validation-result processing_error";
    validationResult.textContent = "VALIDATION ERROR — " + err.message;
  } finally {
    validationSubmitBtn.disabled = !validationEvidenceBlob;
  }
});

async function setValidationPaused(paused) {
  if (!activeValidationSession) return;
  const endpoint = paused ? "pause" : "resume";
  const res = await fetch(
    API_BASE + "/validation/sessions/" +
    encodeURIComponent(activeValidationSession.validation_session_id) + "/" + endpoint,
    { method: "POST" }
  );
  const data = await res.json();
  if (res.ok) renderValidationState(data);
}

validationPauseBtn.addEventListener("click", () => setValidationPaused(true));
validationResumeBtn.addEventListener("click", () => setValidationPaused(false));
validationHelpBtn.addEventListener("click", async () => {
  await setValidationPaused(true);
  showScreen("app");
  questionInput.value =
    `[Validation ${activeValidationSession.validation_session_id}, Step ${activeValidationSession.current_step}] `;
  questionInput.focus();
  const resumeMessage = addMessage(
    "VALIDATION PAUSED. Ask NAVIKA about the current step, then return when ready.",
    "bot"
  );
  const resume = document.createElement("button");
  resume.textContent = "RETURN TO VALIDATION";
  resume.className = "primary";
  resume.addEventListener("click", () => {
    showScreen("validation");
    setValidationPaused(false);
  });
  resumeMessage.appendChild(resume);
});

validationBackBtn.addEventListener("click", () => {
  stopValidationCamera();
  stopValidationPolling();
  showScreen("app");
});

// Navy Day, Intro and Idle are three separate <video> elements, each with
// its own fixed <source> in the HTML -- nothing here ever reassigns .src.
// That used to be a single pair of elements with the source swapped in JS
// (plus a 650ms opacity cross-fade started slightly before the outgoing
// clip actually ended). Every clip is authored so its last frame matches
// the next one's first frame, so the intent was always a hard cut, not a
// blend -- the early-started cross-fade was actually what produced the
// visible stutter, since the incoming layer faded in before the outgoing
// one had reached the matching frame. With three always-loaded elements,
// each stage just plays to its natural end and the next one appears
// instantly (see the "ended" listeners below) -- no timing to get right.
function showHomeVideoLayer(video, visible) {
  video?.classList.toggle("is-active", visible);
}

function activeHomeVideo() {
  if (homeVideoMode === "navyday") return homeNavikaNavyDayVideo;
  if (homeVideoMode === "intro") return homeNavikaVideo;
  if (homeVideoMode === "idle") return homeNavikaIdleVideo;
  return null;
}

function playHomeVideoWithSound(video) {
  if (!video) return;
  video.muted = false;
  video.volume = 1;
  video.play().then(() => {
    if (homeVideoSoundBtn) homeVideoSoundBtn.hidden = true;
  }).catch(() => {
    // Browsers can block audio after an asynchronous login. Keep the video
    // moving silently and expose one clear, user-initiated sound control.
    video.muted = true;
    video.play().catch(() => {});
    if (homeVideoSoundBtn) homeVideoSoundBtn.hidden = false;
  });
}

// Switches which of the three layers is showing. `sound` is only relevant
// for Navy Day / Intro -- Idle always stays muted.
function switchHomeVideo(mode, { sound = false } = {}) {
  homeVideoMode = mode;
  const next = activeHomeVideo();
  [homeNavikaNavyDayVideo, homeNavikaVideo, homeNavikaIdleVideo].forEach(video => {
    if (!video || video === next) return;
    showHomeVideoLayer(video, false);
    video.pause();
  });
  if (!next) return;
  try { next.currentTime = 0; } catch (_) {}
  showHomeVideoLayer(next, true);
  if (sound) playHomeVideoWithSound(next);
  else next.play().catch(() => {});
}

function startHomeIdle() {
  if (homeVideoSoundBtn) homeVideoSoundBtn.hidden = true;
  switchHomeVideo("idle");
}

function startHomeIntro() {
  homeIntroPlayed = true;
  switchHomeVideo("intro", { sound: true });
}

// Indian Navy Day special: a one-time clip that plays before the regular
// welcome intro, gated on both isIndianNavyDay() (4 December only) and
// homeIntroPlayed (once per login, not on every later visit to the hub).
function startHomeNavyDay() {
  homeIntroPlayed = true;
  switchHomeVideo("navyday", { sound: true });
}

function playHomePresence(playIntro = false) {
  if (!homeNavikaVideo) return;
  if (playIntro && !homeIntroPlayed) {
    if (isIndianNavyDay()) startHomeNavyDay();
    else startHomeIntro();
    return;
  }
  if (homeVideoMode) {
    activeHomeVideo()?.play().catch(() => {});
    return;
  }
  startHomeIdle();
}

homeNavikaNavyDayVideo?.addEventListener("ended", () => {
  if (currentUser) startHomeIntro();
});

homeNavikaVideo?.addEventListener("ended", () => {
  if (currentUser) startHomeIdle();
});

homeVideoSoundBtn?.addEventListener("click", () => {
  const video = activeHomeVideo();
  if (!video || (homeVideoMode !== "intro" && homeVideoMode !== "navyday")) {
    homeVideoSoundBtn.hidden = true;
    return;
  }
  video.muted = false;
  video.volume = 1;
  video.play().then(() => {
    homeVideoSoundBtn.hidden = true;
  }).catch(() => {
    video.muted = true;
  });
});

function showScreen(screen) {
  if (screen === "imported-ships") { if (!currentUser || logoutUnconfirmed) return showScreen(authScreen); showScreen("documents"); openDocuments(); return; } // Legacy navigation lands on the unified library.
  if (screen !== "app") closeAssistantHistory();
  if (screen !== "logbook") stopLogbookAutoRefresh();
  const screenName = typeof screen === "string" ? screen : "auth";
  if (logoutUnconfirmed && screenName !== "auth") return;
  // Leaving the Radar System Map frees its 3D scene and drops its address.
  if (screenName !== "subsystem" && subsystemScreen?.style.display === "flex") {
    window.SubsystemModelViewer?.clear();
    stopRadarMapStory();
    clearSubsystemAddress();
  }
  if (screenName === "auth") startAuthServerClock(); else stopAuthServerClock();
  setLoginVideoPlaying(screenName === "auth");
  // Keep privileged surfaces role-gated even if a stale click handler or a
  // manually-triggered DOM event tries to navigate to them. The sidebar is
  // only the first layer; the screen router must enforce the same boundary.
  if (screenName === "superadmin" && !["superadmin", "ship_superadmin"].includes(currentUser?.role)) {
    showHub();
    return;
  }
  if (screenName === "admin" && !["admin", "ship_superadmin", "superadmin"].includes(currentUser?.role)) {
    showHub();
    return;
  }
  const screenFeature = {
    documents: "feature_documents",
    spares: "feature_spares",
    "screen-cast": "feature_screen_cast",
    validation: "feature_validation_mode",
  }[screenName];
  if (screenFeature && !isSiteFeatureEnabled(screenFeature)) {
    if (currentUser?.role === "superadmin") showFeatureDisabledNotice(screenFeature);
    showHub();
    return;
  }
  if (screenName !== "hub") {
    homeNavikaNavyDayVideo?.pause();
    homeNavikaVideo?.pause();
    homeNavikaIdleVideo?.pause();
  }
  [authScreen, navikaIntro, adminPanel, superadminPanel, hubScreen, logbookScreen, maintenanceScreen, documentsScreen, referenceScreen, visualLibraryScreen, safetyLibraryScreen, toolsLibraryScreen, systemLibraryScreen, sparesScreen, defectHistoryScreen, subsystemScreen, screenCastScreen, validationScreen, app]
    .filter(Boolean).forEach(s => { s.style.display = "none"; });
  if (screen === "app") {
    app.style.display = "flex";
    questionInput.focus();
    refreshMicrophoneDevices(false).catch(() => {});
  } else if (screen === "admin") {
    adminPanel.style.display = "flex";
  } else if (screen === "superadmin") {
    superadminPanel.style.display = "flex";
  } else if (screen === "hub") {
    hubScreen.style.display = "flex";
  } else if (screen === "logbook") {
    logbookScreen.style.display = "flex";
  } else if (screen === "maintenance") {
    maintenanceScreen.style.display = "flex";

  } else if (screen === "documents") {
    documentsScreen.style.display = "flex";
  } else if (screen === "reference") {
    referenceScreen.style.display = "flex";
  } else if (screen === "visual-library") {
    visualLibraryScreen.style.display = "flex";
  } else if (screen === "safety-library") {
    safetyLibraryScreen.style.display = "flex";
  } else if (screen === "tools-library") {
    toolsLibraryScreen.style.display = "flex";
  } else if (screen === "system-library") {
    systemLibraryScreen.style.display = "flex";
  } else if (screen === "spares") {
    sparesScreen.style.display = "flex";
  } else if (screen === "defect-history") {
    defectHistoryScreen.style.display = "flex";
  } else if (screen === "subsystem") {
    subsystemScreen.style.display = "flex";
  } else if (screen === "screen-cast") {
    screenCastScreen.style.display = "flex";
    if (currentUser?.token && screenCastFrame && !screenCastFrame.getAttribute("src")) {
      screenCastFrame.src = screenCastFrame.dataset.src;
    }
    setTimeout(refreshQuestRecordingControls, 0);
  } else if (screen === "validation") {
    validationScreen.style.display = "flex";
  } else if (screen === "navika-intro") {
    navikaIntro.style.display = "grid";
  } else {
    screen.style.display = "flex";
  }

  const authenticated = Boolean(currentUser) && !["auth", "login", "navika-intro"].includes(screenName);
  appSidebar.classList.toggle("visible", authenticated);
  appSidebar.setAttribute("aria-hidden", String(!authenticated));
  if (window.matchMedia("(max-width: 860px)").matches) closeMobileSidebar();
  document.body.classList.toggle("app-shell-active", authenticated);
  const isTechnicalLibraryScreen = ["reference", "visual-library", "safety-library", "tools-library", "system-library"].includes(screenName);
  if (isTechnicalLibraryScreen) setTechnicalLibraryFolder(true);
  const navigationScreen = ["visual-library", "safety-library", "tools-library", "system-library"].includes(screenName)
    ? "reference"
    : screenName;
  sidebarButtons.forEach(button => {
    button.classList.toggle("active", button.dataset.screen === navigationScreen);
    if (button.dataset.screen === navigationScreen) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  technicalLibraryToggle?.classList.toggle("active", isTechnicalLibraryScreen);
  technicalLibraryNavButtons.forEach(button => {
    button.classList.toggle("active", button.dataset.libraryScreen === screenName);
    if (button.dataset.libraryScreen === screenName) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  if (screenName === "app" && currentUser) void initializeAssistantHistory();
}

function setTechnicalLibraryFolder(open) {
  technicalLibraryFolder?.classList.toggle("is-open", open);
  technicalLibraryToggle?.setAttribute("aria-expanded", String(open));
  technicalLibraryToggle?.setAttribute("title", `${open ? "Collapse" : "Expand"} Technical Library`);
  const links = document.getElementById("technical-library-links");
  if (links) {
    links.hidden = !open;
    links.inert = !open;
  }
}

// Keeps the password masked by default every time the login form is
// (re)entered, and flips the eye button + aria state together so screen
// readers announce the current visibility, not just the icon.
function setLoginPasswordVisible(visible) {
  loginPassword.type = visible ? "text" : "password";
  if (!loginPasswordToggle) return;
  loginPasswordToggle.setAttribute("aria-label", visible ? "Hide password" : "Show password");
  loginPasswordToggle.setAttribute("aria-pressed", String(visible));
}

const AUTH_ROLE_DESCRIPTIONS = {
  user: "Access the radar maintenance assistant",
  admin: "Access the radar maintenance assistant",
};
const loginButtonText = () => "Login";

// Admin/User is now a segmented toggle on the one auth screen, not a
// separate page -- this just repaints the toggle + description in place.
function setActiveRole(role) {
  selectedLoginRole = role;
  if (authRoleToggle) authRoleToggle.dataset.active = role;
  roleUserBtn.setAttribute("aria-selected", String(role === "user"));
  roleAdminBtn.setAttribute("aria-selected", String(role === "admin"));
  // Tab pattern: only the selected tab is in the Tab order; arrow keys move between them.
  roleUserBtn.tabIndex = role === "user" ? 0 : -1;
  roleAdminBtn.tabIndex = role === "admin" ? 0 : -1;
  if (authRoleDesc) authRoleDesc.textContent = AUTH_ROLE_DESCRIPTIONS[role] || "";
  if (!loginBtn.disabled) loginBtnLabel.textContent = loginButtonText();
}

// Resets the single auth screen back to its default state: User selected,
// fields empty, password masked, no error showing. Shared by first boot,
// logout and session-expiry so those three paths can't drift apart.
function resetAuthScreen() {
  if (!logoutUnconfirmed) { loginForm.inert = false; document.getElementById("logout-retry-btn").hidden = true; }
  setActiveRole("user");
  loginUsername.value = "";
  loginPassword.value = "";
  clearLoginMessage();
  setLoginFieldMessage("username", "");
  setLoginFieldMessage("password", "");
  setLoginPasswordVisible(false);
}

// Login_Background.mp4 loops behind the sign-in card only while that screen
// is showing, so it never uses the GPU behind the other pages. With reduced
// motion requested, it stays paused on its first frame.
const loginVideo = document.getElementById("login-video");
const loginReducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)");
function setLoginVideoPlaying(play) {
  if (!loginVideo) return;
  if (!play || loginReducedMotion?.matches) { loginVideo.pause(); return; }
  loginVideo.play()?.catch(() => {}); // the navy background stays if the video cannot play
}
loginVideo?.addEventListener("playing", () => loginVideo.parentElement.classList.add("is-playing"));
loginVideo?.addEventListener("error", () => loginVideo.parentElement.classList.remove("is-playing"));
loginReducedMotion?.addEventListener?.("change", () => setLoginVideoPlaying(authScreen.style.display === "flex"));

// Login always starts with a blank username; passwords and usernames are never persisted.
function focusLoginField() { loginUsername.focus(); }

function clearLoginMessage() {
  loginError.textContent = "";
}

// A message under one field: an error (red outline) or a warning (Caps Lock).
function setLoginFieldMessage(field, text, warn = false) {
  const wrap = field === "username" ? loginUsernameWrap : loginPasswordWrap;
  const message = field === "username" ? loginUsernameMsg : loginPasswordMsg;
  wrap?.classList.toggle("is-bad", Boolean(text) && !warn);
  if (!message) return;
  message.classList.toggle("is-warn", warn);
  message.textContent = text;
}

function chooseLoginRole(role) {
  setActiveRole(role);
  clearLoginMessage();
  loginUsername.focus();
}

roleAdminBtn.addEventListener("click", () => chooseLoginRole("admin"));
roleUserBtn.addEventListener("click", () => chooseLoginRole("user"));
authRoleToggle?.addEventListener("keydown", event => {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const next = event.key === "Home" ? roleUserBtn : event.key === "End" ? roleAdminBtn
    : (selectedLoginRole === "user" ? roleAdminBtn : roleUserBtn);
  next.click();
  next.focus();
});
// Caps Lock warning under the password field (never replaces an error there).
const loginCapsShown = () => loginPasswordMsg?.classList.contains("is-warn");
["keydown", "keyup"].forEach(type => loginPassword.addEventListener(type, event => {
  const on = Boolean(event.getModifierState?.("CapsLock"));
  if (on && (!loginPasswordMsg.textContent || loginCapsShown())) setLoginFieldMessage("password", "Caps Lock is on.", true);
  else if (!on && loginCapsShown()) setLoginFieldMessage("password", "");
}));
loginPassword.addEventListener("blur", () => { if (loginCapsShown()) setLoginFieldMessage("password", ""); });
loginUsername.addEventListener("input", () => { clearLoginMessage(); setLoginFieldMessage("username", ""); });
loginPassword.addEventListener("input", () => { clearLoginMessage(); if (!loginCapsShown()) setLoginFieldMessage("password", ""); });
// Shake the message box each time a new error appears.
new MutationObserver(() => {
  if (!loginError.textContent) return;
  loginError.classList.remove("is-shaking");
  void loginError.offsetWidth;
  loginError.classList.add("is-shaking");
}).observe(loginError, { childList: true, characterData: true, subtree: true });
loginPasswordToggle?.addEventListener("click", () => setLoginPasswordVisible(loginPassword.type === "password"));

function updateHeaderForUser() {
  if (!currentUser) return;
  const badgeText = currentUser.username.toUpperCase();
  const badgeClass = "badge " + (isAdministrator(currentUser.role) ? "admin" : "user");

  if (userBadge) {
    userBadge.style.display = "inline-block";
    userBadge.textContent = badgeText;
    userBadge.className = badgeClass;
  }
  const canManageUsers = isAdministrator(currentUser.role) || currentUser.role === "superadmin";
  hubAdminBtn.style.display = isAdministrator(currentUser.role) ? "flex" : "none";
  if (sideAdminNavigation) sideAdminNavigation.hidden = !canManageUsers;
  sideAdminBtn.style.display = canManageUsers ? "flex" : "none";
  if (sideSuperadminBtn) sideSuperadminBtn.hidden = !["superadmin", "ship_superadmin"].includes(currentUser.role);

  hubUserBadge.style.display = "inline-block";
  hubUserBadge.textContent = badgeText;
  hubUserBadge.className = badgeClass;
  sideUserRole.className = "side-footer " + (currentUser.role === "ship_superadmin" ? "admin ship_superadmin" : currentUser.role);
  sideUserRole.querySelector("b").textContent = (ROLE_LABELS[currentUser.role] || currentUser.role).toUpperCase();
  if (typeof refreshShipCustomizeButtons === "function") void refreshShipCustomizeButtons();
  sideUserRole.querySelector("small").textContent = currentUser.username.toUpperCase();
}

function showApp() {
  updateHeaderForUser();
  showScreen("app");
}

function showHub() {
  updateHeaderForUser();
  showScreen("hub");
  playHomePresence(false);
  maybeShowMaintenanceToast();
  if (currentUser?.token) {
    startUsbStatusPolling();
    ensureToolsCatalog();
    loadMaintenanceReminders();
  }
  if (subsystemAddressPending && currentUser) {
    subsystemAddressPending = false;
    setTimeout(openSubsystemFromAddress, 0);
  }
}

function setVisualGuideHandoffStatus(message, showConnect = false) {
  if (visualGuideHandoff) {
    visualGuideHandoff.hidden = false;
    visualGuideHandoffStatus.textContent = message;
    visualGuideConnectBtn.hidden = !showConnect;
  }
  if (visualGuideChoiceOverlay && !visualGuideChoiceOverlay.hidden) {
    visualGuideChoiceStatus.textContent = message;
    visualGuideSendBtn.disabled = false;
  }
}

function getScreenCastApi() {
  try {
    return screenCastFrame?.contentWindow?.QuestScreenCast || null;
  } catch (_) {
    return null;
  }
}

async function ensureScreenCastConnection(promptForDevice = false) {
  const api = getScreenCastApi();
  try {
    if (!api) {
      const response = await fetch(API_BASE + "/quest/connect", { method: "POST" });
      const data = await response.json();
      return Boolean(data.connected);
    }
    return promptForDevice
      ? await api.connect()
      : await api.connectAuthorized();
  } catch (error) {
    console.warn("Quest Screen Cast connection failed:", error);
    return false;
  }
}

function stopVisualGuideDevicePolling() {
  if (visualGuideDevicePollTimer) clearInterval(visualGuideDevicePollTimer);
  visualGuideDevicePollTimer = null;
}

async function pollQuestAndStartVisualGuide() {
  if (!pendingVisualGuideContext || activeVisualGuideSession || visualGuideStartInFlight) return;
  visualGuideStartInFlight = true;
  try {
    const sessionsResponse = await fetch(API_BASE + "/visual/sessions");
    if (!sessionsResponse.ok) throw new Error(`Quest session check failed (${sessionsResponse.status})`);
    const sessionsData = await sessionsResponse.json();
    const sessions = Array.isArray(sessionsData.sessions) ? sessionsData.sessions : [];

    if (!sessions.length) {
      const bridgeResponse = await fetch(API_BASE + "/usb/bridge/status");
      const bridge = bridgeResponse.ok ? await bridgeResponse.json() : {};
      if (bridge.connected) {
        setVisualGuideHandoffStatus(
          "Quest USB is connected. Open NAVIKA in the headset and keep it awake while it connects.",
          false,
        );
      } else {
        setVisualGuideHandoffStatus(
          "No authorized Quest is connected. Connect the headset once to continue.",
          true,
        );
      }
      return;
    }

    // list_active_sessions is newest-first. A Visual Guide targets exactly one
    // Unity session, so never broadcast a procedure to every connected Quest.
    const quest = sessions[0];
    setVisualGuideHandoffStatus(`Starting Step 1 on ${quest.device_id}...`, false);
    const isAssistantGuide = pendingVisualGuideContext.mode === "assistant_instruction";
    const response = await fetch(
      API_BASE + (isAssistantGuide ? "/visual-guides/sessions/assistant" : "/visual-guides/sessions"),
      {
      method: "POST",
      headers: { "Content-Type": "application/json" },
        body: JSON.stringify(isAssistantGuide ? {
          title: pendingVisualGuideContext.title,
          steps: pendingVisualGuideContext.steps,
          original_question: pendingVisualGuideContext.originalQuestion,
          username: currentUser?.username || "",
          language: pendingVisualGuideContext.language,
          device_id: quest.device_id,
          visual_session_id: quest.session_id,
        } : {
          fault_id: pendingVisualGuideContext.faultId,
          original_question: pendingVisualGuideContext.originalQuestion,
          username: currentUser?.username || "",
          language: pendingVisualGuideContext.language,
          device_id: quest.device_id,
          visual_session_id: quest.session_id,
        }),
      },
    );
    const data = await response.json();
    if (!response.ok || !data.success) {
      throw new Error(data.detail || data.message || `Guide start failed (${response.status})`);
    }
    activeVisualGuideSession = data.session;
    pendingVisualGuideContext = null;
    stopVisualGuideDevicePolling();
    setVisualGuideHandoffStatus(
      `Step 1 of ${data.session.total_steps} sent to the Quest. Continue with Next or Query inside the headset.`,
      false,
    );
  } catch (error) {
    setVisualGuideHandoffStatus(`Visual Guide waiting: ${error.message}`, true);
  } finally {
    visualGuideStartInFlight = false;
  }
}

async function openVisualGuide(result, originalQuestion) {
  if (!currentUser) return;
  if (!isSiteFeatureEnabled("feature_visual_guide")) {
    showFeatureDisabledNotice("feature_visual_guide");
    return;
  }
  const planSteps = Array.isArray(result?.work_answer?.steps)
    ? result.work_answer.steps
      .map(step => ({ instruction: cleanAssistantText(step?.instruction) }))
      .filter(step => step.instruction)
    : [];
  const mappedGuide = Boolean(result?.fault_id && result?.visual_guide_id);
  if (!mappedGuide && !planSteps.length) {
    alert("This answer does not contain ordered steps that can be sent to Oculus.");
    return;
  }
  pendingVisualGuideContext = {
    mode: mappedGuide ? "approved_fixed_fault" : "assistant_instruction",
    faultId: result.fault_id || "",
    guideId: result.visual_guide_id || "",
    title: result.visual_guide_title || result?.work_answer?.title || "Assistant visual guide",
    steps: planSteps,
    language: result.language || "en",
    originalQuestion: originalQuestion || result.response || "",
  };
  activeVisualGuideSession = null;
  visualGuideHandoff.hidden = false;
  visualGuideHandoffTitle.textContent = pendingVisualGuideContext.title;
  visualGuideChoiceTitle.textContent = pendingVisualGuideContext.title;
  visualGuideChoiceStatus.textContent = mappedGuide
    ? "Connect the Quest USB cable once. NAVIKA will prepare the approved visual guide without starting live streaming."
    : "Send these Assistant instructions to Oculus. They will display and narrate step by step; mapped 3D animations are not required.";
  visualGuideSendBtn.disabled = false;
  visualGuideSendBtn.textContent = "Send guide to Oculus";
  visualGuideCancelBtn.textContent = "Not now";
  void showVisualGuideDeviceStatus();
  visualGuideChoiceOverlay.hidden = false;
}

function formatMaintenanceStatus(task) {
  if (task.action_state === "completed_today" || task.completed_today) return "COMPLETED TODAY";
  if (task.status === "skipped") return "SKIPPED / MISSED";
  if (task.status === "missed") return "MISSED";
  if (task.status === "overdue") {
    const days = Math.abs(task.days_until_due);
    return `OVERDUE ${days} DAY${days === 1 ? "" : "S"}`;
  }
  if (task.status === "due_today") return "DUE TODAY";
  return `DUE IN ${task.days_until_due} DAY${task.days_until_due === 1 ? "" : "S"}`;
}

function maintenanceStatusLabel(task) {
  return formatMaintenanceStatus(task);
}

function maintenanceActionCard(task) {
  return `
    <article class="maintenance-action-card ${escapeHtml(task.status)}">
      <div class="maintenance-action-main">
        <span class="maintenance-drawer-code">${escapeHtml(task.subsystem)}</span>
        <div>
          <h3>${escapeHtml(task.task_name)}</h3>
          <p>${escapeHtml(task.frequency_label)} cycle · Due ${escapeHtml(task.next_due)}</p>
        </div>
      </div>
      <div class="maintenance-action-footer">
        <b>${escapeHtml(formatMaintenanceStatus(task))}</b>
        <button type="button" class="maintenance-complete-btn" data-task-key="${escapeHtml(task.key)}"
          data-task-name="${escapeHtml(task.task_name)}">MARK COMPLETED</button>
      </div>
    </article>
  `;
}

function maintenanceCompactRow(task, variant = "upcoming") {
  const isHistory = variant === "history";
  return `
    <article class="maintenance-compact-row ${variant}">
      <span class="maintenance-drawer-code">${escapeHtml(task.subsystem)}</span>
      <div>
        <h3>${escapeHtml(task.task_name)}</h3>
        <p>${isHistory
          ? `${escapeHtml(task.frequency_label)} cycle · Scheduled ${escapeHtml(task.next_due)}`
          : `${escapeHtml(task.frequency_label)} cycle · Due ${escapeHtml(task.next_due)}`}</p>
        ${isHistory ? `<small>${task.status === "skipped" ? "Skipped" : "Missed"} · Recorded by ${escapeHtml(task.skipped_by || "SYSTEM")}</small>` : ""}
      </div>
      <b>${isHistory ? "CLOSED" : escapeHtml(formatMaintenanceStatus(task))}</b>
    </article>
  `;
}

const hubNotifyPanel = document.getElementById("hub-notify-panel");
const hubNotifyList = document.getElementById("hub-notify-list");
const hubNotifyEmpty = document.getElementById("hub-notify-empty");
const NOTIFICATION_ICONS = {
  warning: '<path d="M12 3 2.5 20h19z"/><path d="M12 10v4M12 17h.01"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
};
let hubNotifications = [];

function maintenanceIsUrgent(task) {
  return ["overdue", "due_today"].includes(task.status);
}

// Notifications: work that is overdue or due today, then work due tomorrow.
// The id includes the due date and status, so a new cycle is a new (unread)
// notification.
function buildMaintenanceNotifications(reminders) {
  return reminders
    .filter(task => maintenanceIsUrgent(task) || (task.status === "due_soon" && task.days_until_due === 1))
    .map(task => {
      const urgent = maintenanceIsUrgent(task);
      const overdueDays = Math.abs(Number(task.days_until_due) || 0);
      return {
        id: `${task.key}|${task.next_due}|${task.status}`,
        task,
        urgent,
        title: task.status === "overdue" ? `Maintenance overdue ${overdueDays} day${overdueDays === 1 ? "" : "s"}`
          : urgent ? "Maintenance due today" : "Due in 1 day",
        text: `${task.subsystem} · ${task.task_name} ${task.status === "overdue" ? "is overdue" : urgent ? "is due today" : "is due tomorrow"}.`,
        when: `Due ${formatDate(task.next_due)}`,
      };
    });
}

function readNotificationsKey() {
  return `navika_read_notifications:${currentUser?.username || ""}`;
}

function readNotificationIds() {
  try { return new Set(JSON.parse(localStorage.getItem(readNotificationsKey()) || "[]")); }
  catch (_) { return new Set(); }
}

function markNotificationsRead(ids) {
  const read = readNotificationIds();
  ids.forEach(id => read.add(id));
  // Only remember notifications that still exist, so the list stays small.
  const current = new Set(hubNotifications.map(item => item.id));
  try { localStorage.setItem(readNotificationsKey(), JSON.stringify([...read].filter(id => current.has(id)))); } catch (_) {}
  renderHubNotificationPanel();
}

function renderHubNotificationPanel() {
  const read = readNotificationIds();
  const initialized = Boolean(latestMaintenanceSchedule?.initialized);
  const unread = hubNotifications.filter(item => !read.has(item.id)).length;
  maintenanceNotificationBadge.hidden = !initialized || unread === 0;
  maintenanceNotificationBadge.textContent = unread > 99 ? "99+" : String(unread);
  hubNotificationsBtn.setAttribute("aria-label", unread ? `Notifications, ${unread} unread` : "Notifications");
  document.getElementById("hub-notify-read-all").disabled = unread === 0;
  hubNotifyList.innerHTML = hubNotifications.map(item => `
    <button type="button" class="hub-notify-item ${read.has(item.id) ? "" : "is-unread"} ${item.urgent ? "is-urgent" : ""}" data-notification-id="${escapeHtml(item.id)}">
      <span class="hub-notify-icon" aria-hidden="true"><svg viewBox="0 0 24 24">${item.urgent ? NOTIFICATION_ICONS.warning : NOTIFICATION_ICONS.clock}</svg></span>
      <span class="hub-notify-copy"><b>${escapeHtml(item.title)}</b><span>${escapeHtml(item.text)}</span><small>${escapeHtml(item.when)}</small></span>
      ${read.has(item.id) ? "" : '<span class="sr-only">Unread</span>'}
    </button>`).join("");
  hubNotifyList.hidden = !hubNotifications.length;
  hubNotifyEmpty.hidden = Boolean(hubNotifications.length);
  if (!initialized) {
    hubNotifyEmpty.innerHTML = "<b>Maintenance setup needed</b>Complete reminder setup to begin maintenance monitoring.";
  } else {
    hubNotifyEmpty.innerHTML = "<b>You are all caught up</b>No new notifications.";
  }
}

function maintenanceDueChip(task) {
  const days = Number(task.days_until_due) || 0;
  const tone = maintenanceIsUrgent(task) ? "urgent" : "soon";
  return `<span class="hub-mc-chip hub-mc-chip--${tone}">${escapeHtml(task.status === "overdue" ? `Overdue ${Math.abs(days)} day${Math.abs(days) === 1 ? "" : "s"}` : task.status === "due_today" ? "Due today" : `Due in ${days} day${days === 1 ? "" : "s"}`)}</span>`;
}

function renderMaintenanceNotifications(schedule) {
  latestMaintenanceSchedule = schedule;
  const reminders = Array.isArray(schedule?.reminders) ? schedule.reminders : [];
  const initialized = Boolean(schedule?.initialized);
  const todayTasks = reminders.filter(maintenanceIsUrgent);
  hubNotificationsBtn.classList.toggle("has-urgent", todayTasks.length > 0);
  hubNotifications = initialized ? buildMaintenanceNotifications(reminders) : [];
  renderHubNotificationPanel();

  if (!initialized) {
    maintenanceNotificationList.innerHTML =
      '<div class="hub-mc-empty">Complete reminder setup to begin maintenance monitoring.</div>';
    return;
  }
  // The drawer's hint lists today's work first, then anything due tomorrow.
  const hintTasks = hubNotifications.map(item => item.task).slice(0, 3);
  maintenanceNotificationList.innerHTML = hintTasks.map(task => `
    <article class="hub-mc-task"><span class="hub-mc-code">${escapeHtml(task.subsystem)}</span><div><b>${escapeHtml(task.task_name)}</b><small>${maintenanceDueChip(task)}${formatDate(task.next_due)}</small></div></article>
  `).join("") || '<div class="hub-mc-empty"><b>No maintenance is due today</b><span>Open Maintenance to review upcoming work and history.</span></div>';
}

function setHubNotificationPanel(open) {
  if (open) hubNotifyPanel.style.setProperty("--hub-notify-top", `${Math.round(hubNotificationsBtn.getBoundingClientRect().bottom + 12)}px`);
  hubNotifyPanel.hidden = !open;
  hubNotificationsBtn.setAttribute("aria-expanded", String(open));
  if (open) hideMaintenanceToast();
}

function markMaintenanceCompleted(button) {
  if (!currentUser || button.disabled) return;
  const task = (latestMaintenanceSchedule?.tasks || []).find(item => item.key === button.dataset.taskKey);
  if (!task) return;
  logbookEditingSer = null;
  logbookFormMode = "maintenance-completion";
  pendingMaintenanceTaskKey = task.key;
  clearLogbookForm();
  const today = new Date().toISOString().slice(0, 10);
  lbFormHeading.textContent = `Complete maintenance — ${task.subsystem}`;
  lbFields.date_occurred.value = today;
  lbFields.completed_on.value = today;
  lbFields.record_type.value = "maintenance";
  lbFields.taken_on_hand.value = today;
  lbFields.defect.value = task.task_name || "Maintenance task";
  lbFields.asset_name.value = task.subsystem_name || task.subsystem || "Machine";
  lbFields.asset_id.value = task.subsystem || "";
  lbFields.cause.value = `Scheduled ${String(task.frequency_label || "maintenance").toLowerCase()} maintenance`;
  lbFields.action_taken.value = task.description || "";
  lbFields.undertaken_by.value = currentUser.username || "";
  lbFields.reported_by.value = currentUser.username || "";
  lbFields.work_status.value = "Completed";
  lbFields.verification_test.value = `${task.task_name || "Maintenance task"} functional check`;
  openLogbookFormDialog();
  document.body.classList.add("logbook-form-open");
  lbFields.actual_work.focus();
}

function openMaintenanceNotifications() {
  if (!currentUser) return;
  hideMaintenanceToast();
  maintenanceNotificationScrim.hidden = false;
  maintenanceNotificationDrawer.classList.add("open");
  maintenanceNotificationDrawer.setAttribute("aria-hidden", "false");
  // Fade the backdrop in on the next frame, unless the drawer was closed meanwhile.
  requestAnimationFrame(() => {
    if (maintenanceNotificationDrawer.classList.contains("open")) maintenanceNotificationScrim.classList.add("visible");
  });
  maintenanceNotificationClose.focus();
}

function closeMaintenanceNotifications() {
  maintenanceNotificationDrawer.classList.remove("open");
  maintenanceNotificationDrawer.setAttribute("aria-hidden", "true");
  maintenanceNotificationScrim.classList.remove("visible");
  setTimeout(() => {
    if (!maintenanceNotificationScrim.classList.contains("visible")) {
      maintenanceNotificationScrim.hidden = true;
    }
  }, 220);
}

function hideMaintenanceToast() {
  if (maintenanceToastTimer) clearTimeout(maintenanceToastTimer);
  maintenanceToastTimer = null;
  maintenanceNotificationToast.classList.remove("show");
  setTimeout(() => {
    if (!maintenanceNotificationToast.classList.contains("show")) {
      maintenanceNotificationToast.hidden = true;
    }
  }, 220);
}

function maybeShowMaintenanceToast() {
  const reminders = Array.isArray(latestMaintenanceSchedule?.reminders)
    ? latestMaintenanceSchedule.reminders
    : [];
  const todayTasks = reminders.filter(task => ["overdue", "due_today"].includes(task.status));
  if (
    maintenanceToastShown ||
    !currentUser ||
    !document.body.classList.contains("app-shell-active") ||
    !todayTasks.length
  ) return;
  const urgent = todayTasks;
  maintenanceToastShown = true;
  const firstTask = urgent[0];
  maintenanceToastTitle.textContent = urgent.length === 1
    ? "Maintenance due today"
    : `${urgent.length} maintenance tasks need review`;
  maintenanceToastText.textContent = urgent.length
    ? `${urgent.length} task${urgent.length === 1 ? " requires" : "s require"} immediate review.`
    : `Next: ${reminders[0].subsystem} · ${reminders[0].task_name} · ${formatMaintenanceStatus(reminders[0])}`;
  maintenanceToastText.textContent = urgent.length === 1
    ? `${firstTask.subsystem} · ${firstTask.task_name}. Review the task and its history.`
    : `${firstTask.subsystem} · ${firstTask.task_name} is first. Review today's work.`;
  maintenanceNotificationToast.hidden = false;
  requestAnimationFrame(() => maintenanceNotificationToast.classList.add("show"));
  maintenanceToastTimer = setTimeout(hideMaintenanceToast, 9000);
}

function renderMaintenanceReminders(schedule) {
  renderMaintenanceNotifications(schedule);
}

async function loadMaintenanceReminders() {
  if (!currentUser?.token) return null;
  if (!currentUser) return null;
  const sessionGeneration = assistantConversationGeneration;
  try {
    const res = await fetch(API_BASE + "/maintenance/schedule");
    if (!res.ok) throw new Error(`Server error ${res.status}`);
    const schedule = await res.json();
    if (sessionGeneration !== assistantConversationGeneration || !currentUser) return null;
    renderMaintenanceReminders(schedule);
    if (maintenanceScreen.style.display === "flex") renderMaintenancePage(schedule);
    return schedule;
  } catch (err) {
    console.error("Could not load maintenance reminders:", err);
    return null;
  }
}

function maintenanceHistoryItems(task) {
  const completed = Array.isArray(task.completion_history) ? task.completion_history.map(item => ({
    type: "Completed", date: item.completed_date, by: item.completed_by || "Not recorded",
  })) : [];
  const missed = Array.isArray(task.missed_history) ? task.missed_history.map(item => ({
    type: item.reason === "skipped" ? "Skipped" : "Missed", date: item.scheduled_due, by: item.skipped_by || "SYSTEM",
  })) : [];
  if (!completed.length && task.last_completed) {
    completed.push({ type: "Last completed", date: task.last_completed, by: task.last_completed_by || "Recorded baseline" });
  }
  const seen = new Set();
  return [...completed, ...missed]
    .sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")))
    .filter(item => {
      const key = `${item.type}:${item.date || ""}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

function maintenanceStatusTone(status) {
  if (status === "completed_today" || status === "resolved") return "resolved";
  if (["overdue", "missed", "skipped"].includes(status)) return "overdue";
  if (status === "due_today") return "today";
  if (status === "due_soon") return "soon";
  return "upcoming";
}

function maintenanceTaskIsCompletedToday(task) {
  return Boolean(task?.completed_today || task?.action_state === "completed_today");
}

function maintenanceNextCycleCopy(task) {
  if (maintenanceTaskIsCompletedToday(task)) {
    return `Completed today — next ${String(task.frequency_label || "maintenance").toLowerCase()} cycle is due ${formatDate(task.next_due)}.`;
  }
  if (task.days_until_due === 0) return "Due today — complete before end of shift.";
  return "Current cycle is ready to complete.";
}

// Maintenance page view state: the tab, machine and cycle filters work
// together with the search box.
let maintenancePageTab = "all";
const MAINTENANCE_CYCLE_ORDER = ["Daily", "Weekly", "Monthly", "Quarterly", "Half-yearly", "Annual"];

function maintenanceNeedsAction(task) {
  return ["overdue", "due_today", "due_soon"].includes(task.status) && !maintenanceTaskIsCompletedToday(task);
}

const MAINTENANCE_TAB_FILTERS = {
  all: () => true,
  action: maintenanceNeedsAction,
  today: task => task.status === "due_today" && !maintenanceTaskIsCompletedToday(task),
  done: maintenanceTaskIsCompletedToday,
};

// Urgency drives the row edge, the status chip colour and the list group.
function maintenanceUrgency(task) {
  if (maintenanceTaskIsCompletedToday(task)) return "done";
  if (["overdue", "missed", "skipped"].includes(task.status)) return "overdue";
  if (task.status === "due_today") return "today";
  if (task.status === "due_soon") return task.days_until_due <= 1 ? "tomorrow" : "soon";
  return "later";
}
const MAINTENANCE_CHIP_TONES = { done: "green", overdue: "red", today: "red", tomorrow: "amber", soon: "amber", later: "blue" };
const MAINTENANCE_GROUPS = [
  { key: "action", label: "Needs action", urgencies: ["overdue", "today", "tomorrow"] },
  { key: "week", label: "This week", urgencies: ["soon"] },
  { key: "later", label: "Later", urgencies: ["later"] },
  { key: "done", label: "Completed today", urgencies: ["done"] },
];

// A previous missed or skipped cycle with no completion recorded after it.
function maintenanceUnresolvedMissedCycle(history) {
  const priorMissed = history.find(item => item.type === "Missed" || item.type === "Skipped");
  const latestCompletion = history.find(item => item.type === "Completed" || item.type === "Last completed");
  if (!priorMissed || (latestCompletion && String(latestCompletion.date || "") >= String(priorMissed.date || ""))) return null;
  return {
    short: `${priorMissed.type} cycle ${formatDate(priorMissed.date).slice(0, 6)}`,
    sentence: `Previous ${priorMissed.type.toLowerCase()} cycle: ${formatDate(priorMissed.date)} — complete this before the next cycle.`,
  };
}

function maintenanceRelativeDue(task) {
  if (maintenanceTaskIsCompletedToday(task)) return "Next cycle scheduled";
  const days = Number(task.days_until_due);
  if (days === 0) return "Today";
  if (days > 0) return `In ${days} day${days === 1 ? "" : "s"}`;
  return "";
}

function maintenanceStatusText(task) {
  return maintenanceTaskIsCompletedToday(task) ? "COMPLETED TODAY" : formatMaintenanceStatus(task);
}

function syncMaintenanceSelect(select, values, allLabel) {
  const current = select.value || "all";
  select.innerHTML = `<option value="all">${allLabel}</option>${values.map(value => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("")}`;
  select.value = values.includes(current) ? current : "all";
}

function getFilteredMaintenancePageTasks(tasks) {
  const query = (maintenancePageSearch.value || "").trim().toLowerCase();
  const machine = maintenancePageMachine.value;
  const cycle = maintenancePageCycle.value;
  const matchesTab = MAINTENANCE_TAB_FILTERS[maintenancePageTab] || MAINTENANCE_TAB_FILTERS.all;
  return tasks.filter(task => {
    if (!matchesTab(task)) return false;
    if (machine !== "all" && task.subsystem !== machine) return false;
    if (cycle !== "all" && task.frequency_label !== cycle) return false;
    if (!query) return true;
    return [task.subsystem, task.subsystem_name, task.task_name, task.description, task.frequency_label, ...(task.tools_required || []), task.status, maintenanceStatusText(task)]
      .some(value => String(value || "").toLowerCase().includes(query));
  });
}

const MAINTENANCE_ICONS = {
  action: '<path d="M12 3 2.5 20h19z"/><path d="M12 10v4M12 17h.01"/>',
  today: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  done: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 2"/>',
  view: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  tick: '<path d="m5 12.5 4.5 4.5L19 7"/>',
};

function maintenanceTaskRow(task, history) {
  const key = escapeHtml(task.key);
  const name = `${task.subsystem} ${task.task_name}`;
  const urgency = maintenanceUrgency(task);
  const completed = urgency === "done";
  const missed = completed ? null : maintenanceUnresolvedMissedCycle(history);
  const tools = (task.tools_required || []).join(", ");
  return `<li class="mt-row mt-row--${urgency}">
    <div class="mt-mach"><span class="mt-code">${escapeHtml(task.subsystem)}</span><span>${escapeHtml(task.subsystem_name || "Machine")}</span></div>
    <div class="mt-task"><b>${escapeHtml(task.task_name)}</b><span class="mt-cycle">${escapeHtml(task.frequency_label)}</span>${tools ? `<span class="mt-tools">${escapeHtml(tools)}</span>` : ""}</div>
    <div class="mt-due"><b>${formatDate(task.next_due)}</b>${maintenanceRelativeDue(task) ? `<small>${maintenanceRelativeDue(task)}</small>` : ""}${missed ? `<span class="mt-missed" title="${escapeHtml(missed.sentence)}"><svg viewBox="0 0 24 24" aria-hidden="true">${MAINTENANCE_ICONS.action}</svg><span aria-hidden="true">${escapeHtml(missed.short)}</span><span class="sr-only">${escapeHtml(missed.sentence)}</span></span>` : ""}</div>
    <div class="mt-last">${task.last_completed ? `<b>${formatDate(task.last_completed)}</b><small>${escapeHtml(task.last_completed_by || "Owner not recorded")}</small>` : "<b>Not completed</b><small>No completed action recorded</small>"}</div>
    <div class="mt-status"><span class="wp-chip wp-chip--${MAINTENANCE_CHIP_TONES[urgency]}">${escapeHtml(maintenanceStatusText(task))}</span>${history.length ? `<small>${history.length} history item${history.length === 1 ? "" : "s"}</small>` : ""}</div>
    <div class="mt-actions">
      <button type="button" class="wp-ib maintenance-view-action" data-task-key="${key}" aria-label="View details: ${escapeHtml(name)}" title="View"><svg viewBox="0 0 24 24" aria-hidden="true">${MAINTENANCE_ICONS.view}</svg></button>
      <button type="button" class="wp-btn wp-btn--primary wp-btn--sm maintenance-ask-action" data-task-key="${key}">Start with Navika</button>
      <button type="button" class="wp-ib wp-ib--ok maintenance-complete-btn" data-task-key="${key}" data-task-name="${escapeHtml(task.task_name)}" aria-label="${completed ? `Completed today: ${escapeHtml(name)}` : `Mark completed: ${escapeHtml(name)}`}" title="${completed ? "Completed today" : "Mark completed"}"${completed ? " disabled" : ""}><svg viewBox="0 0 24 24" aria-hidden="true">${MAINTENANCE_ICONS.tick}</svg></button>
    </div>
  </li>`;
}

function renderMaintenancePage(schedule = latestMaintenanceSchedule) {
  const tasks = Array.isArray(schedule?.tasks) ? schedule.tasks : [];
  const counts = schedule?.counts || {};
  const overdue = counts.overdue || 0;
  const today = counts.due_today || 0;
  const soon = tasks.filter(task => task.status === "due_soon" && !maintenanceTaskIsCompletedToday(task)).length;
  const completedToday = tasks.filter(maintenanceTaskIsCompletedToday).length;
  // History is read once per task per render; the list, card and search all reuse it.
  const historyByKey = new Map(tasks.map(task => [task.key, maintenanceHistoryItems(task)]));
  const historyCount = tasks.filter(task => historyByKey.get(task.key).length > 0).length;
  maintenancePageStats.innerHTML = [
    ["Needs action", "Overdue, today or due soon", overdue + today + soon, "action", "red"],
    ["Due today", "Complete these first", today, "today", "orange"],
    ["Completed today", "Next cycle already scheduled", completedToday, "done", "green"],
    ["History available", "Tasks with prior activity", historyCount, "", "purple"],
  ].map(([label, helper, value, tab, tone]) => {
    const body = `<span class="wp-kpi-icon" aria-hidden="true"><svg viewBox="0 0 24 24">${MAINTENANCE_ICONS[tab || "history"]}</svg></span><span><b>${value}</b><small>${label}</small><em>${helper}</em></span>`;
    return tab
      ? `<button type="button" class="wp-kpi wp-kpi--${tone}" data-maintenance-kpi="${tab}" aria-label="${escapeHtml(`${label}: ${value}. Show these tasks`)}">${body}</button>`
      : `<div class="wp-kpi wp-kpi--${tone} wp-kpi--static">${body}</div>`;
  }).join("");

  maintenanceTabCounts.forEach(count => {
    count.textContent = tasks.filter(MAINTENANCE_TAB_FILTERS[count.dataset.maintenanceCount]).length;
  });
  syncMaintenanceSelect(maintenancePageMachine, [...new Set(tasks.map(task => task.subsystem).filter(Boolean))].sort(), "All machines");
  const cycles = [...new Set(tasks.map(task => task.frequency_label).filter(Boolean))];
  const cycleRank = label => (MAINTENANCE_CYCLE_ORDER.indexOf(label) + 1) || MAINTENANCE_CYCLE_ORDER.length + 1;
  syncMaintenanceSelect(maintenancePageCycle, cycles.sort((a, b) => cycleRank(a) - cycleRank(b) || a.localeCompare(b)), "All cycles");

  const filtered = getFilteredMaintenancePageTasks(tasks).sort((a, b) =>
    String(a.next_due || "").localeCompare(String(b.next_due || "")) || String(a.subsystem || "").localeCompare(String(b.subsystem || "")));
  maintenancePageResults.textContent = filtered.length === tasks.length
    ? `${tasks.length} machine maintenance tasks in the current schedule.`
    : `${filtered.length} of ${tasks.length} maintenance tasks match your filter.`;
  const groups = MAINTENANCE_GROUPS.map(group => ({ ...group, tasks: filtered.filter(task => group.urgencies.includes(maintenanceUrgency(task))) }))
    .filter(group => group.tasks.length);
  maintenancePageList.innerHTML = groups.map(group => `
    <section class="mt-group mt-group--${group.key}" aria-labelledby="maintenance-group-${group.key}">
      <h3 class="mt-group-head" id="maintenance-group-${group.key}"><i aria-hidden="true"></i>${group.label}<em>${group.tasks.length}</em></h3>
      <ul class="mt-rows">${group.tasks.map(task => maintenanceTaskRow(task, historyByKey.get(task.key))).join("")}</ul>
    </section>`).join("")
    || `<div class="wp-empty"><b>No tasks found</b>Try a different search or filter.</div>`;
}

function setMaintenancePageTab(tab) {
  maintenancePageTab = MAINTENANCE_TAB_FILTERS[tab] ? tab : "all";
  maintenanceTabButtons.forEach(button => {
    const active = button.dataset.maintenanceTab === maintenancePageTab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  renderMaintenancePage();
}

function resetMaintenancePageFilters() {
  maintenancePageSearch.value = "";
  maintenancePageMachine.value = "all";
  maintenancePageCycle.value = "all";
  maintenancePageTab = "all";
  maintenanceTabButtons.forEach(button => {
    const active = button.dataset.maintenanceTab === "all";
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
}

async function openMaintenancePage() {
  showScreen("maintenance");
  maintenancePageResults.textContent = "Loading maintenance tasks...";
  await loadMaintenanceReminders();
}

// Ship customization changed the effective task list (see assets/ship-content.js).
function refreshMaintenanceAfterShipChange() {
  if (document.getElementById("maintenance-screen")?.style.display === "flex") void loadMaintenanceReminders();
}

function openMaintenanceDetail(taskKey) {
  const task = (latestMaintenanceSchedule?.tasks || []).find(item => item.key === taskKey);
  if (!task) return;
  const history = maintenanceHistoryItems(task);
  const urgency = maintenanceUrgency(task);
  const completed = urgency === "done";
  const missed = completed ? null : maintenanceUnresolvedMissedCycle(history);
  const key = escapeHtml(task.key);
  maintenanceDetailEyebrow.textContent = `${task.subsystem} · ${task.subsystem_name || "Machine"}`;
  maintenanceDetailTitle.textContent = task.task_name;
  const fields = [
    ["Status", `<span class="wp-chip wp-chip--${MAINTENANCE_CHIP_TONES[urgency]}">${escapeHtml(maintenanceStatusText(task))}</span>`],
    completed ? ["Next cycle", escapeHtml(maintenanceNextCycleCopy(task))] : null,
    ["Cycle", escapeHtml(task.frequency_label)],
    ["Next due", formatDate(task.next_due)],
    missed ? ["Missed cycle", escapeHtml(missed.sentence)] : null,
    ["Tools required", escapeHtml((task.tools_required || []).join(", ") || "Not specified")],
    ["Work to complete", escapeHtml(task.description || task.task_name)],
    ["Last completed", task.last_completed ? `${formatDate(task.last_completed)} · ${escapeHtml(task.last_completed_by || "Owner not recorded")}` : "Not completed"],
  ].filter(Boolean);
  maintenanceDetailContent.innerHTML = `
    <div class="mt-dl">${fields.map(([label, value]) => `<div><small>${label}</small><span>${value}</span></div>`).join("")}
      <div><small>Task history</small>${history.length ? `<ol class="mt-history">${history.map(item => `<li><b>${escapeHtml(item.type)}</b><span>${formatDate(item.date)} · ${escapeHtml(item.by)}</span></li>`).join("")}</ol>` : "<span>No earlier task activity has been recorded.</span>"}</div>
    </div>
    <div class="mt-detail-actions">
      <button type="button" class="wp-btn wp-btn--primary maintenance-ask-action" data-task-key="${key}">Start with Navika</button>
      <button type="button" class="wp-btn maintenance-complete-btn" data-task-key="${key}" data-task-name="${escapeHtml(task.task_name)}"${completed ? " disabled" : ""}>${completed ? "Completed today" : "Mark completed"}</button>
    </div>`;
  maintenanceDetailOverlay.hidden = false;
  document.body.classList.add("logbook-detail-open");
  maintenanceDetailOverlay.querySelector("[data-maintenance-detail-close]").focus();
}

function closeMaintenanceDetail() {
  maintenanceDetailOverlay.hidden = true;
  document.body.classList.remove("logbook-detail-open");
}

async function askNavikaAboutMaintenance(taskKey) {
  const task = (latestMaintenanceSchedule?.tasks || []).find(item => item.key === taskKey);
  if (!task) return;
  closeMaintenanceDetail();
  showPageToast("Opening Navika for this task...");
  showScreen("app");
  await initializeAssistantHistory();
  if (!currentUser) return;
  questionInput.value = `I need to complete the ${task.frequency_label.toLowerCase()} maintenance task "${task.task_name}" for ${task.subsystem_name} (${task.subsystem}). Give me the approved procedure, safety checks, required tools, and completion verification.`;
  sendQuestion();
}

// Bell: a notifications panel under the button. Selecting a notification marks
// it read and opens the Maintenance Center drawer.
hubNotificationsBtn.addEventListener("click", event => {
  event.stopPropagation();
  setHubNotificationPanel(hubNotifyPanel.hidden);
});
hubNotifyPanel.addEventListener("click", event => event.stopPropagation());
document.addEventListener("click", () => { if (!hubNotifyPanel.hidden) setHubNotificationPanel(false); });
document.getElementById("hub-notify-read-all").addEventListener("click", () => markNotificationsRead(hubNotifications.map(item => item.id)));
hubNotifyList.addEventListener("click", event => {
  const item = event.target.closest("[data-notification-id]");
  if (!item) return;
  markNotificationsRead([item.dataset.notificationId]);
  setHubNotificationPanel(false);
  openMaintenanceNotifications();
});
document.getElementById("hub-notify-open-center").addEventListener("click", () => {
  setHubNotificationPanel(false);
  openMaintenanceNotifications();
});
maintenanceNotificationClose.addEventListener("click", closeMaintenanceNotifications);
maintenanceNotificationScrim.addEventListener("click", closeMaintenanceNotifications);
document.getElementById("maintenance-remind-later-btn").addEventListener("click", closeMaintenanceNotifications);
// Toast: selecting it (or Review task) opens the drawer; the timer pauses while hovered.
document.getElementById("maintenance-toast-body").addEventListener("click", () => {
  hideMaintenanceToast();
  openMaintenanceNotifications();
});
document.getElementById("maintenance-toast-dismiss").addEventListener("click", event => {
  event.stopPropagation();
  hideMaintenanceToast();
});
maintenanceNotificationToast.addEventListener("mouseenter", () => {
  if (maintenanceToastTimer) clearTimeout(maintenanceToastTimer);
  maintenanceToastTimer = null;
});
maintenanceNotificationToast.addEventListener("mouseleave", () => {
  if (!maintenanceNotificationToast.classList.contains("show")) return;
  if (maintenanceToastTimer) clearTimeout(maintenanceToastTimer);
  maintenanceToastTimer = setTimeout(hideMaintenanceToast, 4000);
});
maintenanceOpenCenterBtn.addEventListener("click", () => { closeMaintenanceNotifications(); openMaintenancePage(); });
maintenanceRefreshBtn.addEventListener("click", async () => {
  maintenanceRefreshBtn.disabled = true;
  maintenanceRefreshBtn.classList.add("is-busy");
  maintenanceRefreshBtn.setAttribute("aria-busy", "true");
  const schedule = await loadMaintenanceReminders();
  maintenanceRefreshBtn.disabled = false;
  maintenanceRefreshBtn.classList.remove("is-busy");
  maintenanceRefreshBtn.removeAttribute("aria-busy");
  maintenancePageMessage.textContent = schedule ? "" : "Could not refresh maintenance status. Check the connection and try again.";
  if (schedule) showPageToast("Status refreshed");
});
maintenancePageSearch.addEventListener("input", () => renderMaintenancePage());
maintenancePageMachine.addEventListener("change", () => renderMaintenancePage());
maintenancePageCycle.addEventListener("change", () => renderMaintenancePage());
maintenanceTabButtons.forEach(button => button.addEventListener("click", () => setMaintenancePageTab(button.dataset.maintenanceTab)));
// Needs action, Due today and Completed today filter the list; History is display-only.
maintenancePageStats.addEventListener("click", event => {
  const card = event.target.closest("[data-maintenance-kpi]");
  if (card) setMaintenancePageTab(card.dataset.maintenanceKpi);
});
maintenancePageList.addEventListener("click", event => {
  const askButton = event.target.closest(".maintenance-ask-action");
  const completeButton = event.target.closest(".maintenance-complete-btn");
  const viewButton = event.target.closest(".maintenance-view-action");
  if (askButton) askNavikaAboutMaintenance(askButton.dataset.taskKey);
  else if (completeButton) markMaintenanceCompleted(completeButton);
  else if (viewButton) openMaintenanceDetail(viewButton.dataset.taskKey);
});
maintenanceDetailOverlay.addEventListener("click", event => {
  const closeButton = event.target.closest("[data-maintenance-detail-close]");
  const askButton = event.target.closest(".maintenance-ask-action");
  const completeButton = event.target.closest(".maintenance-complete-btn");
  if (closeButton) closeMaintenanceDetail();
  else if (askButton) askNavikaAboutMaintenance(askButton.dataset.taskKey);
  else if (completeButton) markMaintenanceCompleted(completeButton);
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && maintenanceNotificationDrawer.classList.contains("open")) {
    closeMaintenanceNotifications();
  }
  if (event.key === "Escape" && !hubNotifyPanel.hidden) {
    setHubNotificationPanel(false);
    hubNotificationsBtn.focus();
  }
  if (event.key === "Escape" && maintenanceNotificationToast.classList.contains("show")) hideMaintenanceToast();
  if (event.key === "Escape" && !maintenanceDetailOverlay.hidden) closeMaintenanceDetail();
});

async function beginPostLogin() {
  const sessionGeneration = assistantConversationGeneration;
  const schedule = await loadMaintenanceReminders();
  if (sessionGeneration !== assistantConversationGeneration || !currentUser) return;
  if (schedule && !schedule.initialized) {
    maintenanceBaselineDate.max = new Date().toISOString().slice(0, 10);
    maintenanceBaselineDate.value = "";
    maintenanceSetupMessage.textContent = "";
    maintenanceSetupTasks.innerHTML = (schedule.tasks || []).map(task => `
      <label class="maintenance-setup-task">
        <b>${escapeHtml(task.subsystem)}</b>
        <span><b>${escapeHtml(task.task_name)}</b><small>${escapeHtml(task.frequency_label)}</small></span>
        <input type="date" data-task-key="${escapeHtml(task.key)}" max="${maintenanceBaselineDate.max}">
      </label>
    `).join("");
    maintenanceSetupOverlay.style.display = "flex";
    maintenanceBaselineDate.focus();
    return;
  }
  // Login is not blocked by maintenance. The notification control is a brief
  // today-only hint; the full queue is available on the Maintenance page.
  if (false && schedule && Array.isArray(schedule.reminders) && schedule.reminders.length) {
    pendingMaintenanceDecisionKeys = schedule.reminders.map(task => task.key);
    const upcomingCount = Array.isArray(schedule.tasks)
      ? schedule.tasks.filter(task => task.status === "upcoming").length
      : 0;
    const historyCount = Array.isArray(schedule.critical_reminders)
      ? schedule.critical_reminders.length
      : 0;
    maintenanceDecisionSummary.innerHTML = `
      <span><b>${schedule.reminders.length}</b><small>Due soon</small></span>
      <span><b>${upcomingCount}</b><small>Upcoming</small></span>
      <span><b>${historyCount}</b><small>Closed records</small></span>
    `;
    maintenanceDecisionList.innerHTML = schedule.reminders.map(task => `
      <div class="maintenance-decision-item">
        <b class="maintenance-decision-code">${escapeHtml(task.subsystem)}</b>
        <span><b>${escapeHtml(task.task_name)}</b><small>${escapeHtml(task.frequency_label)} cycle · Due ${escapeHtml(task.next_due)}</small></span>
        <b class="maintenance-decision-status">${escapeHtml(formatMaintenanceStatus(task))}</b>
      </div>
    `).join("");
    maintenanceDecisionMessage.textContent = "";
    maintenanceDecisionOverlay.style.display = "flex";
    maintenanceDecisionContinue.focus();
    return;
  }
  showNavikaIntro();
}

maintenanceDecisionSkip.addEventListener("click", async () => {
  if (!currentUser || !pendingMaintenanceDecisionKeys.length) return;
  maintenanceDecisionSkip.disabled = true;
  maintenanceDecisionContinue.disabled = true;
  maintenanceDecisionMessage.textContent = "Snoozing reminders until the next login...";
  try {
    const res = await fetch(API_BASE + "/maintenance/skip", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({
        task_keys: pendingMaintenanceDecisionKeys,
      }),
    });
    if (handleUnauthorized(res)) return;
    const data = await res.json();
    if (!data.success) throw new Error(data.message || "Could not snooze maintenance reminders");
    pendingMaintenanceDecisionKeys = [];
    maintenanceDecisionOverlay.style.display = "none";
    renderMaintenanceReminders(data);
    maintenanceToastShown = true;
    showNavikaIntro();
  } catch (error) {
    maintenanceDecisionMessage.textContent = error.message;
  } finally {
    maintenanceDecisionSkip.disabled = false;
    maintenanceDecisionContinue.disabled = false;
  }
});

maintenanceDecisionContinue.addEventListener("click", () => {
  pendingMaintenanceDecisionKeys = [];
  maintenanceDecisionOverlay.style.display = "none";
  showNavikaIntro();
  setTimeout(openMaintenanceNotifications, 0);
});

maintenanceBaselineDate.addEventListener("change", () => {
  maintenanceSetupTasks.querySelectorAll("input[type=date]").forEach(input => {
    input.value = maintenanceBaselineDate.value;
  });
});

maintenanceSetupSave.addEventListener("click", async () => {
  if (!maintenanceBaselineDate.value) {
    maintenanceSetupMessage.textContent = "Select the previous maintenance completion date.";
    return;
  }
  maintenanceSetupSave.disabled = true;
  maintenanceSetupMessage.textContent = "";
  try {
    const res = await fetch(API_BASE + "/maintenance/initialize", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({
        baseline_date: maintenanceBaselineDate.value,
        task_dates: Object.fromEntries(
          [...maintenanceSetupTasks.querySelectorAll("input[data-task-key]")]
            .filter(input => input.value)
            .map(input => [input.dataset.taskKey, input.value])
        ),
      }),
    });
    if (handleUnauthorized(res)) return;
    const data = await res.json();
    if (!data.success && !data.initialized) {
      maintenanceSetupMessage.textContent = data.message || "Could not initialize reminders.";
      return;
    }
    maintenanceSetupOverlay.style.display = "none";
    renderMaintenanceReminders(data);
    showNavikaIntro();
  } catch (err) {
    maintenanceSetupMessage.textContent = "Connection error: " + err.message;
  } finally {
    maintenanceSetupSave.disabled = false;
  }
});

let navikaIntroTimer = null;

function finishNavikaIntro() {
  if (navikaIntroTimer) clearTimeout(navikaIntroTimer);
  navikaIntroTimer = null;
  window.speechSynthesis?.cancel();
  if (navikaIntroVideo) {
    navikaIntroVideo.pause();
    navikaIntroVideo.currentTime = 0;
  }
  if (homeNavikaNavyDayVideo) {
    homeNavikaNavyDayVideo.pause();
    homeNavikaNavyDayVideo.currentTime = 0;
  }
  if (homeNavikaVideo) {
    homeNavikaVideo.pause();
    homeNavikaVideo.currentTime = 0;
  }
  if (homeNavikaIdleVideo) {
    homeNavikaIdleVideo.pause();
    homeNavikaIdleVideo.currentTime = 0;
  }
  navikaAvatar.classList.remove("speaking");
  navikaHuman.classList.remove("speaking", "waving");
  window.Navika3D?.reset();
  if (currentUser) showHub();
}

function speakNavikaIntroduction() {
  window.speechSynthesis?.cancel();
  playHomePresence(false);
}

function showNavikaIntro() {
  updateHeaderForUser();
  showScreen("hub");
  playHomePresence(true);
  maybeShowMaintenanceToast();
}

navikaStartBtn.addEventListener("click", finishNavikaIntro);
navikaSkipBtn.addEventListener("click", finishNavikaIntro);
navikaIntroVideo?.addEventListener("click", () => {
  if (navikaIntroVideo.paused) {
    speakNavikaIntroduction();
  }
});
async function attemptLogin() {
  if (logoutUnconfirmed) return;
  const username = loginUsername.value.trim();
  const password = loginPassword.value;
  clearLoginMessage();
  // Both empty fields are marked at once; the cursor goes to the first.
  setLoginFieldMessage("username", username ? "" : "Enter your username.");
  setLoginFieldMessage("password", password ? "" : "Enter your password.");
  if (!username) { loginUsername.focus(); return; }
  if (!password) { loginPassword.focus(); return; }

  loginBtn.disabled = true;
  loginBtnLabel.textContent = "Signing in";
  try {
    const res = await fetch(API_BASE + "/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password, expected_role: selectedLoginRole }),
    });
    const data = await res.json();

    if (res.ok && data.success) {
      // Treat every successful login as a hard client-session boundary too.
      // This covers switching accounts from an already-rendered auth screen,
      // not just the normal logout button path.
      clearUserScopedClientState();
      currentUser = { username, role: data.role || "user", token: data.token || null, permissions: data.permissions || [] };
      persistCurrentUser();
      loginPassword.value = "";
      // Re-read public site controls at every account boundary. This keeps a
      // switch changed by another session from leaking into the newly signed
      // in user's navigation (and also refreshes branding consistently).
      await applySiteSettings();
      if (["superadmin", "ship_superadmin"].includes(currentUser.role)) {
        updateHeaderForUser();
        showScreen("superadmin");
        initSuperadminConsole();
        return;
      }
      await beginPostLogin();
    } else {
      loginError.textContent = data.message || "Incorrect username or password";
      loginPassword.value = "";
      loginPassword.focus();
    }
  } catch (err) {
    loginError.textContent = "Connection error: " + err.message;
  } finally {
    loginBtn.disabled = false;
    loginBtnLabel.textContent = loginButtonText();
  }
}

let logoutInFlight = null;
let logoutUnconfirmed = false;
const logoutRetryBtn = document.getElementById("logout-retry-btn");

async function stopLogoutActivity(headers) {
  if (usbStatusTimer) { clearInterval(usbStatusTimer); usbStatusTimer = null; }
  stopLogbookAutoRefresh();
  stopVisualGuideDevicePolling();
  stopValidationPolling();
  stopValidationCamera();
  clearUserScopedClientState({ clearCaches: false });
  if (screenCastFrame) screenCastFrame.removeAttribute("src");
  if (activeQuestRecording?.recorder?.state === "recording") {
    const recorder = activeQuestRecording.recorder;
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error("Local recording shutdown was not confirmed.")), 10000);
      recorder.addEventListener("stop", () => { clearTimeout(timer); resolve(); }, { once: true });
      stopQuestScreenRecording({ save: false });
    });
  }
  if (questCastRecording) {
    const response = await fetch(API_BASE + "/quest/stop-recording", {
      method: "POST", headers, signal: AbortSignal.timeout(10000),
    });
    if (response.status === 401) {
      questCastRecording = null;
      return true; // Revocation/expiry already prevents authenticated shutdown.
    }
    if (!response.ok) throw new Error("Quest recording shutdown was not confirmed.");
    questCastRecording = null;
  }
  return false;
}

function logout() {
  if (logoutInFlight) return logoutInFlight;
  logoutUnconfirmed = true;
  showScreen(authScreen); // Hide operational data immediately, without claiming revocation.
  loginForm.inert = true;
  loginError.textContent = "Signing out...";
  if (logoutRetryBtn) logoutRetryBtn.hidden = true;
  const headers = authHeaders();
  logoutInFlight = (async () => {
    try {
      const shutdownExpired = await stopLogoutActivity(headers);
      const response = await fetch(API_BASE + "/logout", {
        method: "POST", headers, signal: AbortSignal.timeout(10000),
      });
      const data = await response.json().catch(() => ({}));
      if (response.status !== 401 && (!response.ok || data.success !== true)) {
        throw new Error("Server sign out was not confirmed.");
      }
      logoutUnconfirmed = false;
      loginForm.inert = false;
      clearUserScopedClientState();
      [homeNavikaNavyDayVideo, homeNavikaVideo, homeNavikaIdleVideo].forEach(video => {
        if (!video) return;
        video.pause();
        try { video.currentTime = 0; } catch (_) {}
        showHomeVideoLayer(video, false);
      });
      if (homeVideoSoundBtn) homeVideoSoundBtn.hidden = true;
      homeIntroPlayed = false;
      homeVideoMode = "";
      currentUser = null;
      persistCurrentUser();
      resetAuthScreen();
      if (userBadge) userBadge.style.display = "none";
      hubUserBadge.style.display = "none";
      hubAdminBtn.style.display = "none";
      sideAdminNavigation?.setAttribute("hidden", "");
      sideAdminBtn.style.display = "none";
      if (sideSuperadminBtn) sideSuperadminBtn.hidden = true;
      sideUserRole.className = "side-footer";
      sideUserRole.querySelector("b").textContent = "USER";
      sideUserRole.querySelector("small").textContent = "ACTIVE SESSION";
      showScreen(authScreen);
      focusLoginField();
      if (response.status === 401) loginError.textContent = shutdownExpired
        ? "Session expired. Quest recording shutdown could not be confirmed; contact an administrator."
        : "Your session expired. Please log in again.";
      return true;
    } catch (error) {
      loginError.textContent = `${error.message} Sign out is not confirmed. Retry before signing in again.`;
      if (logoutRetryBtn) logoutRetryBtn.hidden = false;
      return false;
    } finally {
      logoutInFlight = null;
    }
  })();
  return logoutInFlight;
}
logoutRetryBtn?.addEventListener("click", logout);

// One form: the Login button and Enter in either field both sign in.
loginForm.addEventListener("submit", event => {
  event.preventDefault();
  if (!loginBtn.disabled) attemptLogin();
});
hubLogoutBtn.addEventListener("click", logout);
if (hubBtn) hubBtn.addEventListener("click", showHub);
hubAssistantBtn.addEventListener("click", () => showScreen("app"));
homeConversationForm?.addEventListener("submit", async event => {
  event.preventDefault();
  const prompt = homePromptInput.value.trim();
  showScreen("app");
  // Restore any saved conversation before inserting the Home draft.
  // The user sends it from the existing composer.
  if (prompt) {
    const username = currentUser?.username;
    await initializeAssistantHistory();
    if (!username || currentUser?.username !== username || app.style.display === "none") return;
    questionInput.value = prompt;
    syncAssistantComposer();
    homePromptInput.value = "";
  }
  if (app.style.display !== "none") questionInput.focus();
});
// Quick-start buttons start the Home question with a phrase and leave the
// cursor at the end, ready to finish the sentence.
document.querySelectorAll("[data-home-prompt-start]").forEach(button => {
  button.addEventListener("click", () => {
    homePromptInput.value = button.dataset.homePromptStart;
    homePromptInput.focus();
    homePromptInput.setSelectionRange(homePromptInput.value.length, homePromptInput.value.length);
  });
});
hubLogbookBtn.addEventListener("click", () => { showScreen("logbook"); openLogbook(); });
hubDocumentsBtn.addEventListener("click", () => { showScreen("documents"); openDocuments(); });
hubReferenceBtn.addEventListener("click", () => openLibrarySection("visual-library"));
hubSubsystemsBtn.addEventListener("click", () => { showScreen("subsystem"); openSubsystemWalkthrough(); });
hubScreenCastBtn.addEventListener("click", () => showScreen("screen-cast"));
if (visualGuideConnectBtn) visualGuideConnectBtn.addEventListener("click", async () => {
  visualGuideConnectBtn.disabled = true;
  setVisualGuideHandoffStatus("Waiting for Quest authorization...", false);
  await ensureScreenCastConnection(true);
  visualGuideConnectBtn.disabled = false;
  await pollQuestAndStartVisualGuide();
});
async function sendVisualGuideToQuest() {
  if (!pendingVisualGuideContext) return;
  visualGuideSendBtn.disabled = true;
  setVisualGuideHandoffStatus("Connecting the protected Quest guidance channel...", false);
  const connected = await ensureScreenCastConnection(false);
  if (!connected) {
    setVisualGuideHandoffStatus("Quest is not ready. Check the USB cable, Developer Mode and the RSA approval inside Oculus, then try again.", true);
    visualGuideSendBtn.disabled = false;
    return;
  }
  await pollQuestAndStartVisualGuide();
  if (activeVisualGuideSession) {
    setVisualGuideHandoffStatus("Guide sent to Oculus. Live streaming remains off unless you choose it.", false);
    visualGuideSendBtn.textContent = "Guide sent";
    visualGuideSendBtn.disabled = true;
    visualGuideCancelBtn.textContent = "Done";
    return;
  }
  setVisualGuideHandoffStatus("Quest USB is connected. Open NAVIKA in the headset to receive your guide.", false);
  visualGuideSendBtn.disabled = false;
  stopVisualGuideDevicePolling();
  visualGuideDevicePollTimer = setInterval(pollQuestAndStartVisualGuide, 2000);
}
visualGuideSendBtn?.addEventListener("click", () => void sendVisualGuideToQuest());
visualGuideLiveBtn?.addEventListener("click", () => {
  visualGuideChoiceOverlay.hidden = true;
  if (visualGuideHandoff) visualGuideHandoff.hidden = true;
  showScreen("screen-cast");
});
// The popup shows whether the headset is connected right now.
async function showVisualGuideDeviceStatus() {
  if (!visualGuideDevice) return;
  visualGuideDevice.dataset.state = "checking";
  visualGuideDeviceText.textContent = "Checking the Quest connection...";
  const status = await refreshUsbStatus();
  if (visualGuideChoiceOverlay.hidden) return;
  if (status?.connected) {
    visualGuideDevice.dataset.state = "ready";
    visualGuideDeviceText.textContent = `${status.device_name || "Quest"} connected and ready`;
  } else {
    visualGuideDevice.dataset.state = "offline";
    visualGuideDeviceText.textContent = status ? "Quest not connected. Connect the USB cable to send the guide." : "Quest status unavailable.";
  }
}

function closeVisualGuideChoice() {
  visualGuideChoiceOverlay.hidden = true;
  if (!activeVisualGuideSession) {
    pendingVisualGuideContext = null;
    stopVisualGuideDevicePolling();
    if (visualGuideHandoff) visualGuideHandoff.hidden = true;
  }
}
visualGuideCancelBtn?.addEventListener("click", closeVisualGuideChoice);
document.getElementById("visual-guide-close-btn")?.addEventListener("click", closeVisualGuideChoice);
// A click on the dimmed area, or Escape, closes it like Not now.
visualGuideChoiceOverlay?.addEventListener("click", event => {
  if (event.target === visualGuideChoiceOverlay) closeVisualGuideChoice();
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && visualGuideChoiceOverlay && !visualGuideChoiceOverlay.hidden) closeVisualGuideChoice();
});
let questLiveViewVisible = false;
let activeQuestRecording = null;
let pendingQuestRecording = null;
let questRecordingStateMessage = "";

// ---------------------------------------------------------------- NAVIKA Cast (MediaProjection)
// The cast viewer (iframe) asks for recording/screenshot actions; this page holds the user's
// session, calls /quest/*, and reports back. Recordings are the headset's own H.264 stream,
// muxed to MP4 on this PC -- never a capture of the browser or the desktop.
let questCastRecording = null;   // {id, startedAt} while the gateway records
let pendingCastRecording = null; // recording waiting in the save dialog
let questCastBusy = false;
let questCastMessage = "";
let questCastScreenshot = null;
let questCastMessageError = false;

function postQuestCastState(extra = {}) {
  screenCastFrame?.contentWindow?.postMessage({
    type: "navika-cast-state",
    signedIn: Boolean(currentUser),
    busy: questCastBusy,
    message: questCastMessage,
    messageError: questCastMessageError,
    screenshot: questCastScreenshot,
    ...extra,
  }, window.location.origin);
}

async function questCastRequest(method, path, body) {
  const response = await fetch(API_BASE + path, {
    method,
    headers: { ...authHeaders(), ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (handleUnauthorized(response)) throw new Error("Your session expired. Please log in again.");
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail;
    throw new Error((detail && detail.message) || (typeof detail === "string" ? detail : "") || "The request failed.");
  }
  return data;
}

async function runQuestCastAction(action) {
  if (!currentUser) {
    questCastMessage = "Sign in to record or take screenshots.";
    questCastMessageError = true;
    postQuestCastState();
    return;
  }
  if (questCastBusy) return;
  questCastBusy = true;
  postQuestCastState();
  // Toasts and the stage flash follow only a confirmed result.
  let done = "";
  try {
    if (action === "start-recording") {
      const data = await questCastRequest("POST", "/quest/start-recording");
      questCastRecording = { id: data.recording_id, startedAt: data.started_at };
      questCastMessage = "";
      showPageToast("Recording started");
    } else if (action === "stop-recording") {
      const data = await questCastRequest("POST", "/quest/stop-recording");
      questCastRecording = null;
      questCastMessage = "";
      openQuestCastRecordingDialog(data.recording);
    } else if (action === "screenshot") {
      const data = await questCastRequest("POST", "/quest/screenshot", {});
      questCastScreenshot = { url: data.url, width: data.width, height: data.height };
      questCastMessage = `Screenshot saved (${data.width}×${data.height}).`;
      showPageToast("Screenshot saved");
    }
    questCastMessageError = false;
    done = action;
  } catch (error) {
    questCastMessage = error.message;
    questCastMessageError = true;
  } finally {
    questCastBusy = false;
    postQuestCastState({ refresh: true, done });
  }
}

function openQuestCastRecordingDialog(recording) {
  if (!recording?.file) {
    questCastMessage = "The recording stopped before the first full picture, so there was nothing to save.";
    questCastMessageError = true;
    postQuestCastState();
    return;
  }
  pendingCastRecording = recording;
  pendingQuestRecording = null;
  questRecordingName.value = `Quest cast ${new Date().toLocaleString()}`;
  questRecordingTags.value = "Quest, live cast";
  const size = recording.width ? ` · ${recording.width}×${recording.height}` : "";
  const early = recording.complete === false ? " · ended early, still playable" : "";
  setQuestRecordingMessage(`${formatQuestRecordingDuration(recording.duration_s || 0)} recorded from the headset${size}${early}. Name it, then save it to Pictures & Videos.`);
  if (questRecordingPreview) {
    questRecordingPreview.src = API_BASE + (recording.url || `/quest/recordings/${encodeURIComponent(recording.id)}/file`);
    questRecordingPreview.hidden = false;
  }
  questRecordingOverlay.hidden = false;
  setTimeout(() => questRecordingName.focus(), 0);
}

function closeQuestCastRecordingDialog() {
  pendingCastRecording = null;
  if (!questRecordingPreview) return;
  questRecordingPreview.pause();
  questRecordingPreview.removeAttribute("src");
  questRecordingPreview.load();
  questRecordingPreview.hidden = true;
}

// The page header chip shows the real headset and USB state from the cast panel.
function renderCastUsbChip(quest) {
  const chip = document.getElementById("cast-usb-chip");
  const text = document.getElementById("cast-usb-chip-text");
  if (!chip || !quest?.checked) return;
  const name = quest.device_name || "Quest";
  let state = "disconnected";
  let label = "Quest not connected. Connect the USB cable.";
  if (!quest.gateway_running) label = "Quest gateway not running. Restart NAVIKA.";
  else if (quest.connected) { state = "connected"; label = `${name} connected by USB`; }
  else if (quest.state === "approve_rsa") label = "Approve USB debugging in the headset";
  else if (["usb_detected", "connecting"].includes(quest.state)) { state = "checking"; label = "Checking the Quest connection..."; }
  chip.dataset.state = state;
  if (text.textContent !== label) text.textContent = label;
}

// Narrow windows: the panel stacks its cards and the page scrolls as one.
function applyCastLayout({ stacked, height }) {
  const workspace = screenCastFrame?.parentElement;
  if (!workspace) return;
  workspace.classList.toggle("is-stacked", Boolean(stacked));
  screenCastFrame.style.height = stacked && height ? `${height}px` : "";
}

window.addEventListener("message", event => {
  if (event.origin !== window.location.origin || event.source !== screenCastFrame?.contentWindow) return;
  if (event.data?.type === "navika-cast-toast") return void showPageToast(String(event.data.text || ""));
  if (event.data?.type === "navika-cast-layout") return applyCastLayout(event.data);
  if (event.data?.type === "navika-cast-action") {
    if (event.data.action !== "cast-stopped") void runQuestCastAction(event.data.action);
    return;
  }
  if (event.data?.type !== "navika-cast-status") return;
  renderCastUsbChip(event.data.quest);
  const cast = event.data.cast || {};
  if (questCastRecording && !cast.recording?.active) {
    // The cast ended while recording (Stop Cast, cable, headset menu). The gateway already
    // closed the MP4 at that point, so offer it for saving instead of losing it.
    const finished = questCastRecording;
    questCastRecording = null;
    const last = cast.last_recording;
    if (last?.id === finished.id && questRecordingOverlay.hidden) openQuestCastRecordingDialog(last);
  } else if (!questCastRecording && cast.recording?.active) {
    questCastRecording = { id: cast.recording.id, startedAt: cast.recording.started_at };
  }
});

function formatQuestRecordingDuration(seconds = 0) {
  const value = Math.max(0, Math.floor(seconds));
  return `${String(Math.floor(value / 60)).padStart(2, "0")}:${String(value % 60).padStart(2, "0")}`;
}

function setQuestRecordingMessage(message = "", type = "") {
  if (!questRecordingMessage) return;
  questRecordingMessage.textContent = message;
  questRecordingMessage.className = `quest-recording-message${type ? ` ${type}` : ""}`;
}

function refreshQuestRecordingControls() {
  const isRecording = Boolean(activeQuestRecording?.recorder?.state === "recording");
  const canSave = Boolean(currentUser);
  const defaultMessage = !canSave
    ? "Sign in to save a recording."
    : isRecording
      ? "Recording the live display..."
      : questLiveViewVisible
        ? "Live display ready to record."
        : "Start the live display before recording.";
  const message = questRecordingStateMessage || defaultMessage;
  if (questRecordingStatus) questRecordingStatus.textContent = message;
  screenCastFrame?.contentWindow?.postMessage({
    type: "navika-quest-recording-state",
    visible: questLiveViewVisible,
    canRecord: questLiveViewVisible && canSave,
    recording: isRecording,
    timer: isRecording && activeQuestRecording
      ? formatQuestRecordingDuration((Date.now() - activeQuestRecording.startedAt) / 1000)
      : "00:00",
    message,
  }, window.location.origin);
  postQuestCastState();
}

function getQuestLiveCanvas() {
  // The display is same-origin, so NAVIKA can record its drawn image without
  // asking Unity or the transport package to create or save a second stream.
  return screenCastFrame?.contentDocument?.querySelector("#video-container .crop-frame canvas") || null;
}

function clearQuestRecordingTimer() {
  if (activeQuestRecording?.timer) clearInterval(activeQuestRecording.timer);
  if (questRecordingTimer) questRecordingTimer.textContent = "00:00";
}

async function isPlayableQuestRecording(blob) {
  if (!blob || blob.size < 1024) return false;
  const url = URL.createObjectURL(blob);
  const video = document.createElement("video");
  video.preload = "metadata";
  return new Promise(resolve => {
    const done = value => { URL.revokeObjectURL(url); resolve(value); };
    const timeout = setTimeout(() => done(false), 5000);
    video.onloadedmetadata = () => {
      clearTimeout(timeout);
      // Browser-recorded WebM can legitimately report an infinite duration
      // while still being a decodable, playable local video.
      done(video.videoWidth > 0 && video.videoHeight > 0 && (!Number.isFinite(video.duration) || video.duration > 0));
    };
    video.onerror = () => { clearTimeout(timeout); done(false); };
    video.src = url;
  });
}

function startQuestScreenRecording() {
  if (activeQuestRecording?.recorder?.state === "recording") return;
  const source = getQuestLiveCanvas();
  if (!source || !source.width || !source.height || !questLiveViewVisible) {
    questRecordingStateMessage = "Wait for the live headset image before recording.";
    refreshQuestRecordingControls();
    return;
  }
  if (!currentUser) {
    questRecordingStateMessage = "Sign in to save recordings.";
    refreshQuestRecordingControls();
    return;
  }
  const mimeType = ["video/webm;codecs=vp8", "video/webm;codecs=vp9", "video/webm"].find(type => MediaRecorder.isTypeSupported(type)) || "";
  try {
    // Encode a fixed 16:9 frame owned by NAVIKA. Quest video may renegotiate
    // its size; resizing an encoded canvas can create a WebM that cannot play.
    // The complete headset view is contained in the TV-style landscape frame
    // rather than stretched or cropped.
    const recordingCanvas = document.createElement("canvas");
    recordingCanvas.width = 1280;
    recordingCanvas.height = 720;
    const recordingContext = recordingCanvas.getContext("2d", { alpha: false });
    if (!recordingContext) throw new Error("Browser video recording is unavailable");
    const paintFrame = () => {
      const sourceRatio = source.width / source.height;
      const targetRatio = recordingCanvas.width / recordingCanvas.height;
      const scale = sourceRatio > targetRatio
        ? recordingCanvas.width / source.width
        : recordingCanvas.height / source.height;
      const width = Math.round(source.width * scale);
      const height = Math.round(source.height * scale);
      const x = Math.round((recordingCanvas.width - width) / 2);
      const y = Math.round((recordingCanvas.height - height) / 2);
      recordingContext.fillStyle = "#0e1b2a";
      recordingContext.fillRect(0, 0, recordingCanvas.width, recordingCanvas.height);
      recordingContext.drawImage(source, 0, 0, source.width, source.height, x, y, width, height);
    };
    const paint = () => {
      if (activeQuestRecording?.recorder?.state !== "recording") return;
      paintFrame();
      activeQuestRecording.frameRequest = requestAnimationFrame(paint);
    };
    paintFrame();
    const stream = recordingCanvas.captureStream(24);
    const recorder = new MediaRecorder(stream, mimeType ? { mimeType, videoBitsPerSecond: 4_000_000 } : undefined);
    const recording = { recorder, stream, recordingCanvas, frameRequest: 0, chunks: [], startedAt: Date.now(), timer: null };
    activeQuestRecording = recording;
    recorder.ondataavailable = event => { if (event.data.size) recording.chunks.push(event.data); };
    recorder.onerror = () => {
      setQuestRecordingMessage("Recording stopped unexpectedly. It was not saved.", "error");
      void finishQuestScreenRecording(recording, false);
    };
    recorder.onstop = () => void finishQuestScreenRecording(recording, true);
    recorder.start(1000);
    recording.frameRequest = requestAnimationFrame(paint);
    questRecordingStateMessage = "Recording the live display...";
    recording.timer = setInterval(() => {
      if (questRecordingTimer) questRecordingTimer.textContent = formatQuestRecordingDuration((Date.now() - recording.startedAt) / 1000);
      refreshQuestRecordingControls();
    }, 250);
    refreshQuestRecordingControls();
  } catch (error) {
    questRecordingStateMessage = `Could not start recording: ${error.message}`;
    refreshQuestRecordingControls();
  }
}

function stopQuestScreenRecording({ save = true } = {}) {
  const recording = activeQuestRecording;
  if (!recording?.recorder || recording.recorder.state !== "recording") return;
  recording.save = save;
  try { recording.recorder.requestData(); } catch {}
  recording.recorder.stop();
}

async function finishQuestScreenRecording(recording, defaultSave) {
  if (activeQuestRecording !== recording) return;
  clearQuestRecordingTimer();
  activeQuestRecording = null;
  if (recording.frameRequest) cancelAnimationFrame(recording.frameRequest);
  recording.stream?.getTracks().forEach(track => track.stop());
  questRecordingStateMessage = "";
  refreshQuestRecordingControls();
  if (!recording.save && recording.save !== undefined || !defaultSave) {
    questRecordingStateMessage = "Recording discarded because the live display stopped.";
    refreshQuestRecordingControls();
    return;
  }
  const mimeType = recording.recorder.mimeType || "video/webm";
  const blob = new Blob(recording.chunks, { type: mimeType });
  if (!await isPlayableQuestRecording(blob)) {
    questRecordingStateMessage = "The recording could not be verified and was not saved.";
    refreshQuestRecordingControls();
    return;
  }
  pendingQuestRecording = { blob, durationSeconds: (Date.now() - recording.startedAt) / 1000 };
  questRecordingName.value = `Quest display ${new Date().toLocaleString()}`;
  questRecordingTags.value = "Quest, live display";
  setQuestRecordingMessage("Clip verified. Add a name, then save it to Pictures & Videos.");
  questRecordingOverlay.hidden = false;
  setTimeout(() => questRecordingName.focus(), 0);
}

async function saveQuestLiveRecording(blob, filename, durationSeconds, metadata = {}) {
  if (!currentUser) {
    return { success: false, message: "Sign in before saving a recording." };
  }
  const safeName = String(filename || `Quest Capture ${new Date().toISOString().replace(/[:.]/g, "-")}.webm`);
  const formData = new FormData();
  const fallbackName = `Quest Capture ${Math.max(1, Math.round(durationSeconds || 0))} sec`;
  formData.append("display_name", String(metadata.name || fallbackName).trim() || fallbackName);
  formData.append("tags", String(metadata.tags || "").trim());
  formData.append("source", String(metadata.source || "Quest live screen recording").trim());
  formData.append("video_file", blob, safeName);
  try {
    const response = await fetch(API_BASE + "/screen-recordings/upload", {
      method: "POST",
      headers: authHeaders(),
      body: formData,
    });
    if (handleUnauthorized(response)) {
      return { success: false, message: "Your session expired. Please log in again." };
    }
    const data = await response.json();
    return { success: Boolean(data.success), message: data.message || (data.success ? "Recording saved to Pictures & Videos." : "Recording could not be saved.") };
  } catch (error) {
    return { success: false, message: `Recording could not be saved: ${error.message}` };
  }
}

if (screenCastFrame) screenCastFrame.addEventListener("load", () => {
  if (!currentUser?.token) return;
  refreshQuestRecordingControls();
  if (!pendingVisualGuideContext) return;
  setTimeout(async () => {
    await ensureScreenCastConnection(false);
    await pollQuestAndStartVisualGuide();
  }, 0);
});
window.addEventListener("message", event => {
  if (event.origin !== window.location.origin || event.source !== screenCastFrame?.contentWindow) return;
  if (event.data?.type === "navika-quest-recording-action") {
    if (event.data.action === "start") startQuestScreenRecording();
    if (event.data.action === "stop") stopQuestScreenRecording({ save: true });
    return;
  }
  if (event.data?.type !== "navika-quest-screen-cast-status") return;
  questLiveViewVisible = event.data.state === "connected";
  if (!questLiveViewVisible && activeQuestRecording?.recorder?.state === "recording") {
    stopQuestScreenRecording({ save: false });
  }
  if (!questLiveViewVisible) questRecordingStateMessage = "";
  refreshQuestRecordingControls();
  if (pendingVisualGuideContext && event.data.state === "connected") {
    setVisualGuideHandoffStatus("Quest connected. Waiting for the Unity APK session...", false);
    pollQuestAndStartVisualGuide();
  }
});
questRecordingDiscardBtn?.addEventListener("click", async () => {
  if (pendingCastRecording) {
    const id = pendingCastRecording.id;
    closeQuestCastRecordingDialog();
    questRecordingOverlay.hidden = true;
    setQuestRecordingMessage("");
    try {
      await questCastRequest("DELETE", `/quest/recordings/${encodeURIComponent(id)}`);
      questCastMessage = "Recording discarded.";
      questCastMessageError = false;
    } catch (error) {
      questCastMessage = error.message;
      questCastMessageError = true;
    }
    postQuestCastState();
    return;
  }
  pendingQuestRecording = null;
  questRecordingOverlay.hidden = true;
  setQuestRecordingMessage("");
  questRecordingStateMessage = "Recording discarded.";
  refreshQuestRecordingControls();
});
questRecordingForm?.addEventListener("submit", async event => {
  event.preventDefault();
  if (pendingCastRecording) {
    const name = questRecordingName.value.trim();
    if (!name) return questRecordingName.focus();
    const button = questRecordingForm.querySelector('button[type="submit"]');
    button.disabled = true;
    setQuestRecordingMessage("Saving recording to Pictures & Videos...");
    try {
      await questCastRequest("POST", `/quest/recordings/${encodeURIComponent(pendingCastRecording.id)}/save`, {
        name,
        tags: questRecordingTags.value.trim(),
      });
      closeQuestCastRecordingDialog();
      questRecordingOverlay.hidden = true;
      setQuestRecordingMessage("");
      questCastMessage = "Recording saved to Pictures & Videos.";
      questCastMessageError = false;
      postQuestCastState();
      showPageToast("Recording saved");
    } catch (error) {
      setQuestRecordingMessage(error.message, "error");
    } finally {
      button.disabled = false;
    }
    return;
  }
  if (!pendingQuestRecording) return;
  const name = questRecordingName.value.trim();
  if (!name) return questRecordingName.focus();
  const button = questRecordingForm.querySelector('button[type="submit"]');
  button.disabled = true;
  setQuestRecordingMessage("Saving recording to Pictures & Videos...");
  const filename = `${name.replace(/[\\/:*?"<>|]+/g, "-").replace(/\s+/g, " ").trim() || "Quest Display"}.webm`;
  const result = await saveQuestLiveRecording(pendingQuestRecording.blob, filename, pendingQuestRecording.durationSeconds, {
    name,
    tags: questRecordingTags.value.trim(),
    source: "Quest live screen recording",
  });
  button.disabled = false;
  if (!result.success) return setQuestRecordingMessage(result.message || "Recording could not be saved.", "error");
  pendingQuestRecording = null;
  questRecordingOverlay.hidden = true;
  questRecordingStateMessage = "Recording saved to Pictures & Videos.";
  refreshQuestRecordingControls();
  setQuestRecordingMessage("");
});
if (screenCastBackBtn) screenCastBackBtn.addEventListener("click", async () => {
  // Keep the one-cable bridge active so Assistant and validation can continue.
  stopVisualGuideDevicePolling();
  showScreen("hub");
});
if (logbookBackBtn) logbookBackBtn.addEventListener("click", () => showScreen("hub"));
if (documentsBackBtn) documentsBackBtn.addEventListener("click", () => showScreen("hub"));
if (referenceBackBtn) referenceBackBtn.addEventListener("click", () => showScreen("hub"));
if (subsystemBackBtn) subsystemBackBtn.addEventListener("click", () => showScreen("hub"));

// ==================== ADMIN PANEL ====================

let adminUsersCache = [];
let adminFilter = "all";
let adminEditingUser = null;
let adminRemoveTarget = null;
// While a request runs the open dialog cannot be closed or submitted again.
let adminBusy = false;
// The control that opened a dialog. The table re-renders after a change, so
// focus returns to the same row's button (or Add team member if it is gone).
let adminReturnFocus = null;

const PERMISSION_LABELS = {
  "logbook.write": "Logbook",
  "documents.manage": "Documents",
  "users.manage": "Users",
};

const ADMIN_ICONS = {
  "logbook.write": '<path d="M3 5.5C5 4.5 8.5 4.5 12 6.5c3.5-2 7-2 9-1V19c-2-1-5.5-1-9 1-3.5-2-7-2-9-1z"/><path d="M12 6.5V20"/>',
  "documents.manage": '<path d="M6 3h8l5 5v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
  "users.manage": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 7M21.5 20a6 6 0 0 0-4-5.6"/>',
  shield: '<path d="M12 3 4.5 6v5.5c0 4.5 3.2 8 7.5 9.5 4.3-1.5 7.5-5 7.5-9.5V6z"/><path d="m9 12 2.2 2.2L15.5 10"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
  remove: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
};
const adminIcon = name => `<svg viewBox="0 0 24 24" aria-hidden="true">${ADMIN_ICONS[name]}</svg>`;
const adminInitials = user => String(user.full_name || user.username || "?").trim().split(/\s+/).map(word => word[0]).slice(0, 2).join("").toUpperCase();

function renderAdminPermissionPills(user) {
  if (isAdministrator(user.role)) return `<span class="admin-pill admin-pill--all">${adminIcon("shield")}Full access</span>`;
  const permissions = Array.isArray(user.permissions) ? user.permissions : [];
  if (!permissions.length) return '<span class="admin-muted">No extra permissions</span>';
  return permissions.map(p => `<span class="admin-pill">${ADMIN_ICONS[p] ? adminIcon(p) : ""}${escapeHtml(PERMISSION_LABELS[p] || p)}</span>`).join("");
}

function renderAdminUsers(users) {
  adminUsersCache = Array.isArray(users) ? users : [];
  const counts = {
    all: adminUsersCache.length,
    admin: adminUsersCache.filter(user => isAdministrator(user.role)).length,
  };
  counts.user = counts.all - counts.admin;
  if (adminUsersTotal) adminUsersTotal.textContent = String(counts.all);
  if (adminUsersAdmin) adminUsersAdmin.textContent = String(counts.admin);
  if (adminUsersStandard) adminUsersStandard.textContent = String(counts.user);
  document.querySelectorAll("[data-admin-count]").forEach(count => { count.textContent = String(counts[count.dataset.adminCount]); });

  const query = String(adminUserSearch?.value || "").trim().toLowerCase();
  const visibleUsers = adminUsersCache.filter(user => {
    if (adminFilter === "admin" && !isAdministrator(user.role)) return false;
    if (adminFilter === "user" && user.role !== "user") return false;
    const text = `${user.full_name || ""} ${user.username || ""}`.toLowerCase();
    return !query || text.includes(query);
  });
  document.getElementById("admin-users-count").textContent = `Showing ${visibleUsers.length} of ${adminUsersCache.length} people`;

  // Mirrors the server's account policy: a Ship Super Admin account is managed
  // by the Platform Admin; an Admin's fellow administrators are protected, while the
  // Ship Super Admin manages its ship's Admins. Nobody can remove their own account.
  const actor = currentUser?.role;
  adminUsersBody.innerHTML = visibleUsers.map(user => {
    const isAdmin = isAdministrator(user.role);
    const name = user.full_name || user.username;
    const protectedAccount = user.role === "ship_superadmin" || (user.role === "admin" && !["ship_superadmin", "superadmin"].includes(actor));
    const actions = protectedAccount
      ? `<span class="admin-protected">${adminIcon("lock")}${user.role === "ship_superadmin" ? "Managed by the Platform Admin" : "Protected account"}</span>`
      : `<button type="button" class="wp-ib admin-edit-user" data-user="${escapeHtml(user.username)}" aria-label="Edit ${escapeHtml(name)}" title="Edit">${adminIcon("edit")}</button>${user.username !== currentUser?.username ? `<button type="button" class="wp-ib wp-ib--danger admin-remove-user" data-user="${escapeHtml(user.username)}" aria-label="Remove ${escapeHtml(name)}" title="Remove access">${adminIcon("remove")}</button>` : ""}`;
    return `<tr>
      <td><div class="admin-person"><span class="admin-avatar" aria-hidden="true">${escapeHtml(adminInitials(user))}</span><span><b>${escapeHtml(name)}</b><small>@${escapeHtml(user.username)}</small></span></div></td>
      <td><span class="wp-chip ${isAdmin ? "wp-chip--purple" : "wp-chip--blue"}">${escapeHtml(ROLE_LABELS[user.role] || "Technician")}</span></td>
      <td><div class="admin-pills">${renderAdminPermissionPills(user)}</div></td>
      <td><div class="admin-row-actions">${actions}</div></td>
    </tr>`;
  }).join("") || `<tr class="admin-empty-row"><td colspan="4"><div class="wp-empty"><b>No people found</b>Try a different search or filter.</div></td></tr>`;
}

function setAdminFilter(filter) {
  adminFilter = ["admin", "user"].includes(filter) ? filter : "all";
  document.querySelectorAll("[data-admin-tab]").forEach(tab => {
    const active = tab.dataset.adminTab === adminFilter;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  renderAdminUsers(adminUsersCache);
}

async function loadAdminUsers() {
  try {
    const res = await fetch(API_BASE + "/admin/users/list", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
    });
    if (handleUnauthorized(res)) return;
    const data = await res.json();
    if (res.ok && data.success) {
      renderAdminUsers(data.users);
    } else {
      adminMessage.className = "auth-message admin-message error";
      adminMessage.textContent = data.message || "Failed to load users";
    }
  } catch (err) {
    adminMessage.className = "auth-message admin-message error";
    adminMessage.textContent = "Connection error: " + err.message;
  }
}

// ---- Add / edit dialog (one centred dialog for both) ----
const adminUserDialog = document.getElementById("admin-user-dialog");
const adminUserForm = document.getElementById("admin-user-form");
const adminDialogMessage = document.getElementById("admin-dialog-message");
const adminPasswordToggle = document.getElementById("admin-password-toggle");
const adminRoleInputs = document.querySelectorAll('input[name="admin-user-role"]');
const adminPermissionInputs = addUserPermissions.querySelectorAll('input[type="checkbox"]');
const ADMIN_PASSWORD_LEVELS = [["", ""], ["Weak", "#e5342d"], ["Fair", "#e07b12"], ["Good", "#e0a312"], ["Strong", "#15935f"]];

function adminSelectedRole() {
  return document.querySelector('input[name="admin-user-role"]:checked')?.value || "user";
}

// Administrators hold every permission, so their switches show on and locked.
// Switching back to Technician restores the choices made before, so trying
// the Administrator card never silently grants every permission.
let adminTechnicianPermissions = null;
function applyAdminRoleToPermissions() {
  const isAdmin = adminSelectedRole() === "admin";
  document.getElementById("admin-admin-note").hidden = !isAdmin;
  addUserPermissions.classList.toggle("is-locked", isAdmin);
  if (isAdmin && !adminTechnicianPermissions) {
    adminTechnicianPermissions = new Set([...adminPermissionInputs].filter(input => input.checked).map(input => input.value));
  }
  adminPermissionInputs.forEach(input => {
    input.disabled = isAdmin;
    if (isAdmin) input.checked = true;
    else if (adminTechnicianPermissions) input.checked = adminTechnicianPermissions.has(input.value);
  });
  if (!isAdmin) adminTechnicianPermissions = null;
}

function updateAdminPasswordMeter() {
  const value = addUserPassword.value;
  let score = 0;
  if (value.length >= 8) score += 1;
  if (/[a-z]/.test(value) && /[A-Z]/.test(value)) score += 1;
  if (/\d/.test(value)) score += 1;
  if (/[^A-Za-z0-9]/.test(value)) score += 1;
  if (value) score = Math.max(score, 1);
  const [label, color] = ADMIN_PASSWORD_LEVELS[score];
  document.querySelectorAll("#admin-password-meter i").forEach((bar, index) => {
    bar.classList.toggle("on", index < score);
    bar.style.setProperty("--c", color);
  });
  document.getElementById("admin-password-strength").textContent = label;
}

function setAdminFieldError(fieldId, hasError) {
  const field = document.getElementById(fieldId);
  field.classList.toggle("has-error", hasError);
  field.querySelector("input")?.setAttribute("aria-invalid", String(hasError));
}

function focusAdminReturn() {
  const target = adminReturnFocus;
  if (!target) return;
  const button = target.username
    ? adminUsersBody.querySelector(`.${target.kind}[data-user="${CSS.escape(target.username)}"]`)
    : null;
  (button || document.getElementById("admin-add-user-open"))?.focus();
}

function openAdminUserDialog(user = null) {
  adminEditingUser = user;
  adminReturnFocus = { username: user?.username, kind: "admin-edit-user" };
  adminUserForm.reset();
  ["admin-field-name", "admin-field-username", "admin-field-password"].forEach(id => setAdminFieldError(id, false));
  adminDialogMessage.textContent = "";
  adminDialogMessage.className = "auth-message";
  addUserFullname.value = user ? user.full_name || "" : "";
  addUserUsername.value = user ? user.username : "";
  addUserUsername.readOnly = Boolean(user);
  addUserPassword.value = "";
  addUserPassword.type = "password";
  adminPasswordToggle.textContent = "Show";
  adminPasswordToggle.setAttribute("aria-pressed", "false");
  adminPasswordToggle.setAttribute("aria-label", "Show password");
  updateAdminPasswordMeter();
  const role = isAdministrator(user?.role) ? "admin" : "user";
  adminRoleInputs.forEach(input => { input.checked = input.value === role; });
  // Only an administrator can grant the administrator role.
  const canGrantAdmin = ["admin", "ship_superadmin", "superadmin"].includes(currentUser?.role);
  adminRoleInputs.forEach(input => { if (input.value === "admin") input.disabled = !canGrantAdmin; });
  const granted = new Set(Array.isArray(user?.permissions) ? user.permissions : []);
  adminPermissionInputs.forEach(input => { input.disabled = false; input.checked = granted.has(input.value); });
  adminTechnicianPermissions = null;
  applyAdminRoleToPermissions();
  document.getElementById("admin-user-dialog-eyebrow").textContent = user ? "Edit account" : "New account";
  document.getElementById("admin-user-dialog-title").textContent = user ? `Edit ${user.full_name || user.username}` : "Add a new team member";
  document.getElementById("admin-user-dialog-description").textContent = user
    ? "Update the details below. Choose Administrator only for people who manage user accounts."
    : "Enter the details below. Choose Administrator only for people who manage user accounts.";
  document.getElementById("admin-password-required").hidden = Boolean(user);
  document.getElementById("admin-password-hint").textContent = user
    ? "Leave blank to keep the current password."
    : "At least 8 characters. The person can change it later.";
  addUserBtn.textContent = user ? "Save changes" : "Add account";
  addUserBtn.disabled = false;
  adminUserDialog.showModal();
  (user ? addUserPassword : addUserFullname).focus();
}

function closeAdminDialogs() {
  if (adminUserDialog.open) adminUserDialog.close();
  if (adminRemoveDialog.open) adminRemoveDialog.close();
}

async function submitAdminUserForm(event) {
  event.preventDefault();
  const full_name = addUserFullname.value.trim();
  const username = addUserUsername.value.trim();
  const password = addUserPassword.value;
  const role = adminSelectedRole();
  const permissions = role === "admin" ? [] : [...adminPermissionInputs].filter(input => input.checked).map(input => input.value);
  const editing = Boolean(adminEditingUser);

  const nameBad = !full_name;
  const usernameTaken = !editing && adminUsersCache.some(user => user.username === username);
  const usernameBad = !editing && (!/^[a-z0-9]+$/.test(username) || usernameTaken);
  document.getElementById("admin-username-error").textContent = usernameTaken ? "This username is already taken." : "Please enter a valid username.";
  const passwordBad = editing ? Boolean(password) && password.length < 8 : password.length < 8;
  setAdminFieldError("admin-field-name", nameBad);
  setAdminFieldError("admin-field-username", usernameBad);
  setAdminFieldError("admin-field-password", passwordBad);
  if (nameBad || usernameBad || passwordBad) {
    adminDialogMessage.className = "auth-message error";
    adminDialogMessage.textContent = "Please check the highlighted fields.";
    adminUserForm.querySelector(".has-error input")?.focus();
    return;
  }

  if (adminBusy) return;
  adminBusy = true;
  addUserBtn.disabled = true;
  addUserBtn.textContent = editing ? "Saving…" : "Adding…";
  adminDialogMessage.className = "auth-message";
  adminDialogMessage.textContent = "";
  let saved = false;
  try {
    const res = await fetch(API_BASE + (editing ? "/admin/users/update" : "/admin/users/add"), {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify(editing
        ? { target_username: adminEditingUser.username, full_name, role, permissions, password: password || null }
        : { username, password, full_name, role, permissions }),
    });
    if (handleUnauthorized(res)) return;
    if (editing && res.status === 404) throw new Error("Editing accounts needs the updated NAVIKA server. Restart the server and try again.");
    const data = await res.json();
    if (!res.ok || !data.success) throw new Error(data.message || data.detail || "Could not save this account");
    saved = true;
  } catch (err) {
    adminDialogMessage.className = "auth-message error";
    adminDialogMessage.textContent = err.message.startsWith("Failed to fetch") ? "Connection error: " + err.message : err.message;
  } finally {
    adminBusy = false;
    addUserBtn.disabled = false;
    addUserBtn.textContent = editing ? "Save changes" : "Add account";
  }
  if (!saved) return;
  if (!editing) adminReturnFocus = { username, kind: "admin-edit-user" };
  closeAdminDialogs();
  adminMessage.textContent = "";
  showPageToast(editing ? "Changes saved" : `Account added for ${full_name}`);
  await loadAdminUsers();
  focusAdminReturn();
}

// ---- Remove access (with confirmation) ----
const adminRemoveDialog = document.getElementById("admin-remove-dialog");

const adminRemoveConfirm = document.getElementById("admin-remove-confirm");
const adminRemoveMessage = document.getElementById("admin-remove-message");

function confirmAdminRemove(user) {
  adminRemoveTarget = user;
  adminReturnFocus = { username: user.username, kind: "admin-remove-user" };
  document.getElementById("admin-remove-title").textContent = `Remove access for ${user.full_name || user.username}?`;
  adminRemoveMessage.textContent = "";
  adminRemoveMessage.className = "auth-message admin-remove-message";
  adminRemoveConfirm.disabled = false;
  adminRemoveConfirm.textContent = "Remove access";
  adminRemoveDialog.showModal();
  adminRemoveDialog.querySelector("[data-admin-dialog-close]").focus();
}

// The confirmation stays open until the server answers: it closes on success
// and shows the reason in place on failure.
async function adminDeleteUser(targetUsername) {
  if (adminBusy) return;
  adminBusy = true;
  adminRemoveConfirm.disabled = true;
  adminRemoveConfirm.textContent = "Removing…";
  adminRemoveMessage.textContent = "";
  let removed = false;
  try {
    const res = await fetch(API_BASE + "/admin/users/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({
        target_username: targetUsername,
      }),
    });
    if (handleUnauthorized(res)) return;
    const data = await res.json();
    if (!res.ok || !data.success) throw new Error(data.message || data.detail || "Could not remove access");
    removed = true;
  } catch (err) {
    adminRemoveMessage.className = "auth-message admin-remove-message error";
    adminRemoveMessage.textContent = err.message.startsWith("Failed to fetch") ? "Connection error: " + err.message : err.message;
  } finally {
    adminBusy = false;
    adminRemoveConfirm.disabled = false;
    adminRemoveConfirm.textContent = "Remove access";
  }
  if (!removed) return;
  adminRemoveDialog.close();
  adminMessage.textContent = "";
  showPageToast("Access removed");
  await loadAdminUsers();
  focusAdminReturn();
}

function openAdminPanel() {
  showScreen("admin");
  adminMessage.textContent = "";
  closeAdminDialogs();
  loadAdminUsers();
}

document.getElementById("admin-add-user-open").addEventListener("click", () => openAdminUserDialog());
adminUserForm.addEventListener("submit", submitAdminUserForm);
adminRoleInputs.forEach(input => input.addEventListener("change", applyAdminRoleToPermissions));
addUserPassword.addEventListener("input", updateAdminPasswordMeter);
adminPasswordToggle.addEventListener("click", () => {
  const show = addUserPassword.type === "password";
  addUserPassword.type = show ? "text" : "password";
  adminPasswordToggle.textContent = show ? "Hide" : "Show";
  adminPasswordToggle.setAttribute("aria-pressed", String(show));
  adminPasswordToggle.setAttribute("aria-label", show ? "Hide password" : "Show password");
});
[adminUserDialog, adminRemoveDialog].forEach(dialog => {
  dialog.querySelectorAll("[data-admin-dialog-close]").forEach(button => button.addEventListener("click", () => { if (!adminBusy) dialog.close(); }));
  // A click on the dimmed background (outside the dialog box) closes it;
  // Escape is handled by the browser's dialog behaviour.
  dialog.addEventListener("mousedown", event => { if (event.target === dialog && !adminBusy) dialog.close(); });
  dialog.addEventListener("cancel", event => { if (adminBusy) event.preventDefault(); });
  dialog.addEventListener("close", focusAdminReturn);
});
adminRemoveConfirm.addEventListener("click", () => {
  if (adminRemoveTarget) adminDeleteUser(adminRemoveTarget.username);
});
adminUsersBody.addEventListener("click", event => {
  const editButton = event.target.closest(".admin-edit-user");
  const removeButton = event.target.closest(".admin-remove-user");
  const user = adminUsersCache.find(item => item.username === (editButton || removeButton)?.dataset.user);
  if (!user) return;
  if (editButton) openAdminUserDialog(user);
  else confirmAdminRemove(user);
});
adminUserSearch?.addEventListener("input", () => renderAdminUsers(adminUsersCache));
document.querySelectorAll("[data-admin-tab]").forEach(tab => tab.addEventListener("click", () => setAdminFilter(tab.dataset.adminTab)));
document.querySelectorAll("[data-admin-filter]").forEach(card => card.addEventListener("click", () => setAdminFilter(card.dataset.adminFilter)));

hubAdminBtn.addEventListener("click", openAdminPanel);
adminCloseBtn?.addEventListener("click", showHub);

// The import panel opens on demand -- collapsed, it stays a slim bar above the
// entries table instead of pushing the logbook itself off the first screen.
const LOGBOOK_IMPORT_PROMPT = "Drag your completed file here";
const LOGBOOK_IMPORT_HINT = "or click to browse — .xlsx or .csv";

function setLogbookImportOpen(open) {
  if (!logbookImportCard) return;
  const wasOpen = !logbookImportCard.hidden;
  logbookImportCard.hidden = !open;
  document.body.classList.toggle("logbook-import-open", open);
  if (open) {
    logbookImportMessage.textContent = "";
    logbookImportCard.querySelector("[data-logbook-import-close]").focus();
  } else if (wasOpen) {
    resetLogbookImportFile();
    logbookImportOpenBtn?.focus();
  }
}

function formatLogbookImportSize(bytes) {
  if (!Number.isFinite(bytes)) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function syncLogbookImportFile() {
  const file = logbookImportFile?.files?.[0];
  logbookImportDrop?.classList.toggle("has-file", Boolean(file));
  if (logbookImportFilename) logbookImportFilename.textContent = file ? file.name : LOGBOOK_IMPORT_PROMPT;
  if (logbookImportDropHint) {
    logbookImportDropHint.textContent = file
      ? `${formatLogbookImportSize(file.size)} · ready to import`
      : LOGBOOK_IMPORT_HINT;
  }
}

function resetLogbookImportFile() {
  if (logbookImportFile) logbookImportFile.value = "";
  syncLogbookImportFile();
}

logbookImportOpenBtn?.addEventListener("click", () => setLogbookImportOpen(true));
logbookImportCard?.querySelector("[data-logbook-import-close]").addEventListener("click", () => setLogbookImportOpen(false));
// A click on the dimmed area around the pop-up (not inside it) closes it.
logbookImportCard?.addEventListener("click", event => {
  if (event.target === logbookImportCard) setLogbookImportOpen(false);
});
logbookImportFile?.addEventListener("change", syncLogbookImportFile);
// The file input covers the whole dropzone, so the browser handles the drop
// natively (firing "change" above); these only drive the hover styling.
["dragenter", "dragover"].forEach(name => {
  logbookImportDrop?.addEventListener(name, () => logbookImportDrop.classList.add("is-dragging"));
});
["dragleave", "dragend", "drop"].forEach(name => {
  logbookImportDrop?.addEventListener(name, () => logbookImportDrop.classList.remove("is-dragging"));
});

async function attemptLogbookImport() {
  const file = logbookImportFile.files[0];
  if (!file) {
    logbookImportMessage.className = "logbook-import-message error";
    logbookImportMessage.textContent = "Choose a .xlsx or .csv file first";
    return;
  }
  const formData = new FormData();
  formData.append("import_file", file);
  logbookImportBtn.disabled = true;
  logbookImportMessage.className = "logbook-import-message";
  logbookImportMessage.textContent = "Importing...";
  try {
    const res = await fetch(API_BASE + "/logbook/import", {
      method: "POST",
      headers: authHeaders(),
      body: formData,
    });
    if (handleUnauthorized(res)) return;
    const data = await res.json();
    logbookImportMessage.className = data.success ? "logbook-import-message success" : "logbook-import-message error";
    logbookImportMessage.textContent = data.message || data.detail || "Import failed";
    if (data.success) {
      setLogbookImportOpen(false);
      showPageToast(data.message || "Import complete");
      logbookRenderSignature = "";
      await loadLogbook({ forceRender: true });
    }
  } catch (err) {
    logbookImportMessage.className = "logbook-import-message error";
    logbookImportMessage.textContent = "Connection error: " + err.message;
  } finally {
    logbookImportBtn.disabled = false;
  }
}
logbookImportBtn?.addEventListener("click", attemptLogbookImport);

async function downloadLogbookImportTemplate() {
  logbookImportTemplateBtn.disabled = true;
  logbookImportMessage.className = "logbook-import-message";
  logbookImportMessage.textContent = "Preparing sample Excel file...";
  try {
    const res = await fetch(API_BASE + "/logbook/import/template", { headers: authHeaders() });
    if (handleUnauthorized(res)) return;
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || "Template download failed");
    }
    const blob = await res.blob();
    const downloadUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = "NAVIKA_Historical_Defects_Import_Template.xlsx";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);
    logbookImportMessage.className = "logbook-import-message success";
    logbookImportMessage.textContent = "Sample Excel file downloaded — fill it in, then upload it below";
  } catch (err) {
    logbookImportMessage.className = "logbook-import-message error";
    logbookImportMessage.textContent = err.message;
  } finally {
    logbookImportTemplateBtn.disabled = false;
  }
}
logbookImportTemplateBtn?.addEventListener("click", downloadLogbookImportTemplate);

// ==================== SUPERADMIN CONSOLE ====================
// Reached only via attemptLogin() routing a role==="superadmin" session
// here instead of the normal hub -- see the top of this file for the
// hidden-credential login path (same /login endpoint, same form).
// Seven surfaces (settings, users, faults, reference content, maintenance
// tasks, branding, audit log), each backed by the /superadmin/* and
// /admin/users/* endpoints. Edits are kept per surface until saved, and an
// orange dot in the control-room list marks a surface with unsaved changes.
const superadminTabs = document.getElementById("superadmin-tabs");
const saById = id => document.getElementById(id);
// escapeHtml() leaves quote marks alone; values here also go inside attributes.
const saEsc = value => escapeHtml(value).replace(/"/g, "&quot;").replace(/'/g, "&#39;");
const SA_SVG = {
  edit: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16zM13 7l4 4"/></svg>',
  plus: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>',
  x: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  up: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6"/></svg>',
  down: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M6 13l6 6 6-6"/></svg>',
  chevron: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>',
};
const SA_PERMISSIONS = {
  "logbook.write": "Logbook",
  "documents.manage": "Documents",
  "users.manage": "Users",
};
const SA = {
  token: null,
  tab: "settings",
  loaded: {},
  dirty: {},
  settings: { schema: [], saved: {}, draft: {} },
  users: [],
  editingUser: null,
  faults: [],
  fault: null,          // the fault open in the editor (null = new)
  faultMode: "steps",   // "steps" | "text"
  faultSteps: [],
  ref: { key: "safety", doc: null, original: "", section: null, open: new Set(), json: false, query: "", confirmDel: null },
  tasks: { code: "AAG", data: null, original: "", freq: null, open: null, confirmDel: null },
  audit: [],
  branding: { path: "", file: null, previewUrl: null, confirmReset: false },
};

async function saApi(path, options = {}) {
  const headers = { ...authHeaders(), ...(options.headers || {}) };
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    options = { ...options, body: JSON.stringify(options.json) };
  }
  const res = await fetch(API_BASE + path, { ...options, headers });
  if (handleUnauthorized(res)) throw new Error("Please sign in again.");
  let data = {};
  try { data = await res.json(); } catch (_) { /* empty body */ }
  if (!res.ok || data.success === false) {
    const detail = Array.isArray(data.detail) ? data.detail.map(item => item.msg).join(", ") : data.detail;
    throw new Error(detail || data.message || `The request failed (${res.status})`);
  }
  return data;
}

function saMessage(id, text = "", tone = "") {
  const el = saById(id);
  if (!el) return;
  el.className = "sa-message" + (tone ? " " + tone : "");
  el.textContent = text;
}

function saSetDirty(tab, dirty) {
  SA.dirty[tab] = Boolean(dirty);
  superadminTabs?.querySelector(`[data-tab="${tab}"] .sa-dirty`)?.toggleAttribute("hidden", !dirty);
  const pill = { reference: "sa-ref-dirty", maintenance: "sa-tasks-dirty" }[tab];
  if (pill) saById(pill).hidden = !dirty;
}

const SA_LABELS = {
  first_aid_electric_shock: "First aid for electric shock", safety_equipment_required: "Safety equipment",
  maintenance_installation_and_workshop_tools: "Maintenance, installation and workshop tools",
  repair_facility_stes_and_ate: "Repair facility STEs and ATE", rpet: "RPET", iff: "IFF", slb: "SLB",
};
const saHuman = key => {
  const raw = String(key);
  if (SA_LABELS[raw] || SA_LABELS[raw.toLowerCase()]) return SA_LABELS[raw] || SA_LABELS[raw.toLowerCase()];
  // Units at the end of a key read better in brackets: width_mm -> "Width (mm)".
  const text = raw.replace(/_(mm|kg|kw|kva|hz|mhz|ghz|v|vdc|rpm|minutes|hours|seconds)$/i, (m, unit) => ` (${unit.length <= 3 ? unit.toUpperCase().replace("MM", "mm").replace("KG", "kg") : unit.toLowerCase()})`)
    .replace(/[_-]+/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
};
const saPlural = (count, word, plural = word + "s") => `${count} ${count === 1 ? word : plural}`;

// ---- Dialog helpers: backdrop click and Escape close, except while saving.
function saDialogBusy(dialog, busy) {
  if (busy) dialog.dataset.busy = "true"; else delete dialog.dataset.busy;
  dialog.querySelectorAll("button, input, select, textarea").forEach(control => {
    if (busy) { control.dataset.wasDisabled = control.disabled ? "1" : ""; control.disabled = true; }
    else if (control.dataset.wasDisabled !== undefined) { control.disabled = control.dataset.wasDisabled === "1"; delete control.dataset.wasDisabled; }
  });
}
superadminPanel?.querySelectorAll("dialog.sa-dialog").forEach(dialog => {
  dialog.addEventListener("cancel", event => { if (dialog.dataset.busy) event.preventDefault(); });
  dialog.addEventListener("mousedown", event => { if (event.target === dialog && !dialog.dataset.busy) dialog.close("cancel"); });
  dialog.querySelectorAll("[data-sa-close]").forEach(button => button.addEventListener("click", () => { if (!dialog.dataset.busy) dialog.close("cancel"); }));
});

// One confirmation window for every "are you sure" in the console. With an
// action, the window stays open while it runs and shows its error, if any.
let saConfirmState = null;
const saConfirmDialog = saById("sa-confirm-dialog");
function saConfirm({ eyebrow = "Please confirm", title, text, confirm = "Confirm", cancel = "Cancel", danger = false, action = null }) {
  saById("sa-confirm-eyebrow").textContent = eyebrow;
  saById("sa-confirm-title").textContent = title;
  saById("sa-confirm-text").textContent = text;
  const ok = saById("sa-confirm-ok");
  ok.textContent = confirm;
  ok.classList.toggle("wp-btn--primary", !danger);
  ok.classList.toggle("sa-btn-danger", danger);
  ok.classList.toggle("is-confirm", danger);
  saById("sa-confirm-cancel").textContent = cancel;
  saMessage("sa-confirm-message");
  const returnFocus = document.activeElement;
  saConfirmDialog.showModal();
  saById("sa-confirm-cancel").focus();
  return new Promise(resolve => { saConfirmState = { resolve, action, returnFocus }; });
}
// Settled by the buttons themselves: the dialog's "close" event arrives a
// moment later and could otherwise answer a confirmation opened since.
function saConfirmFinish(result) {
  const state = saConfirmState;
  saConfirmState = null;
  if (saConfirmDialog.open) saConfirmDialog.close();
  if (!state) return;
  if (state.returnFocus?.isConnected) state.returnFocus.focus();
  state.resolve(result);
}
saById("sa-confirm-cancel").addEventListener("click", () => { if (!saConfirmDialog.dataset.busy) saConfirmFinish(false); });
saById("sa-confirm-ok").addEventListener("click", async () => {
  const state = saConfirmState;
  if (!state || saConfirmDialog.dataset.busy) return;
  if (state.action) {
    const ok = saById("sa-confirm-ok");
    const label = ok.textContent;
    saDialogBusy(saConfirmDialog, true);
    ok.textContent = "Working…";
    try {
      await state.action();
    } catch (err) {
      saDialogBusy(saConfirmDialog, false);
      ok.textContent = label;
      saMessage("sa-confirm-message", err.message, "error");
      return;
    }
    saDialogBusy(saConfirmDialog, false);
    ok.textContent = label;
  }
  saConfirmFinish(true);
});
// Escape or a click on the backdrop: treat as Cancel (unless it reopened).
saConfirmDialog.addEventListener("close", () => { if (!saConfirmDialog.open && saConfirmState) saConfirmFinish(false); });

// ---- Control-room navigation.
function saShowTab(tab) {
  // Ship Super Admins can use every control-room surface except installation
  // registration/reset, which stays on the Platform Admin-only Ship tab.
  if (currentUser?.role === "ship_superadmin" && tab === "ships") return;
  SA.tab = tab;
  superadminTabs.querySelectorAll(".sa-nav-item").forEach(item => {
    const active = item.dataset.tab === tab;
    item.classList.toggle("is-active", active);
    if (active) item.setAttribute("aria-current", "page"); else item.removeAttribute("aria-current");
  });
  superadminPanel.querySelectorAll(".sa-panel").forEach(panel => { panel.hidden = panel.dataset.tabPanel !== tab; });
  // Lists without edits refresh on every visit; editors keep unsaved work.
  if (tab === "settings" && !SA.loaded.settings) loadSuperadminSettings();
  else if (tab === "users") loadSuperadminUsers();
  else if (tab === "faults" && !SA.loaded.faults) loadSuperadminFaults();
  else if (tab === "reference" && !SA.loaded.reference) loadSuperadminReference(SA.ref.key);
  else if (tab === "maintenance" && !SA.loaded.maintenance) loadSuperadminMaintenance(SA.tasks.code);
  else if (tab === "branding") loadSuperadminBranding();
  else if (tab === "audit") loadSuperadminAudit();
  else if (tab === 'ships') loadSuperadminShips();
}
superadminTabs?.addEventListener("click", event => {
  const item = event.target.closest(".sa-nav-item");
  if (item) saShowTab(item.dataset.tab);
});

function initSuperadminConsole() {
  // A new sign-in starts the console fresh; returning from the hub keeps edits.
  if (SA.token !== currentUser?.token) {
    SA.token = currentUser?.token;
    SA.loaded = {};
    Object.keys(SA.dirty).forEach(tab => saSetDirty(tab, false));
    SA.ref = { ...SA.ref, doc: null, original: "", section: null, open: new Set(), json: false, query: "", confirmDel: null };
    SA.tasks = { ...SA.tasks, data: null, original: "", freq: null, open: null, confirmDel: null };
  }
  if (currentUser?.role === "ship_superadmin") {
    superadminTabs?.querySelectorAll('.sa-nav-item').forEach(item => {
      item.hidden = item.dataset.tab === "ships";
    });
    if (SA.tab === "ships") SA.tab = "settings";
  } else {
    superadminTabs?.querySelectorAll('.sa-nav-item').forEach(item => { item.hidden = false; });
  }
  saShowTab(SA.tab);
  // The Super Admin item sits at the end of the sidebar list; keep it in view.
  sideSuperadminBtn?.scrollIntoView({ block: "nearest" });
}

window.addEventListener("beforeunload", event => {
  if (superadminPanel?.style.display !== "none" && Object.values(SA.dirty).some(Boolean)) {
    event.preventDefault();
    event.returnValue = "";
  }
});

// ==================== Settings (schema-driven) ====================
const SA_GROUPS = [
  ["ai_llm", "LLM and Ollama"], ["ai_stt", "Speech-to-text"], ["ai_tts", "Text-to-speech"],
  ["ai_retrieval", "Retrieval tuning"], ["ai_validation", "Validation and AR"], ["ai_conversation", "Conversation memory"],
  ["site_security", "Session and lockout"], ["site_uploads", "Document uploads"], ["site_branding", "Site name and logo"],
  ["site_announcement", "Announcement banner"], ["site_features", "Feature switches"],
];

async function loadSuperadminSettings() {
  saMessage("superadmin-settings-message");
  try {
    const [schemaData, valuesData] = await Promise.all([saApi("/superadmin/settings/schema"), saApi("/superadmin/settings/values")]);
    const schema = schemaData.schema || [];
    const values = valuesData.values || {};
    const saved = {};
    schema.forEach(field => { saved[field.key] = values[field.key] ?? field.default; });
    SA.settings = { schema, saved, draft: { ...saved } };
    SA.loaded.settings = true;
    renderSuperadminSettings();
  } catch (err) {
    saById("superadmin-settings-groups").innerHTML = "";
    saMessage("superadmin-settings-message", `Settings could not be loaded: ${err.message}`, "error");
  }
}

function saSettingControl(field) {
  const id = `sa-setting-${field.key}`;
  const value = SA.settings.draft[field.key];
  if (field.type === "toggle") {
    return `<label class="sa-switch"><input type="checkbox" id="${id}" data-key="${saEsc(field.key)}" ${value ? "checked" : ""}><span></span></label>`;
  }
  if (field.type === "select") {
    return `<select class="sa-input" id="${id}" data-key="${saEsc(field.key)}">${(field.choices || []).map(choice => `<option ${choice === value ? "selected" : ""}>${saEsc(choice)}</option>`).join("")}</select>`;
  }
  const limits = field.type === "number" ? `${field.min !== undefined ? ` min="${field.min}"` : ""}${field.max !== undefined ? ` max="${field.max}"` : ""} step="${field.step || (field.integer ? 1 : "any")}"` : "";
  return `<input class="sa-input" id="${id}" data-key="${saEsc(field.key)}" type="${field.type === "number" ? "number" : "text"}"${limits} value="${saEsc(String(value ?? ""))}" autocomplete="off">`;
}

function saNumberLimits(field) {
  if (field.type !== "number" || (field.min === undefined && field.max === undefined)) return "";
  if (field.min !== undefined && field.max !== undefined) return `Between ${field.min} and ${field.max}${field.integer ? ", whole numbers" : ""}.`;
  return field.min !== undefined ? `At least ${field.min}.` : `At most ${field.max}.`;
}

function renderSuperadminSettings() {
  const byGroup = {};
  SA.settings.schema.forEach(field => { (byGroup[field.group] ||= []).push(field); });
  const order = [...SA_GROUPS.map(([key]) => key), ...Object.keys(byGroup).filter(key => !SA_GROUPS.some(([g]) => g === key))];
  saById("superadmin-settings-groups").innerHTML = order.filter(key => byGroup[key]).map(key => `
    <div class="sa-group"><h3>${saEsc((SA_GROUPS.find(([g]) => g === key) || [key, saHuman(key)])[1])}</h3>
      ${byGroup[key].map(field => `<div class="sa-fr">
        <div class="sa-fl"><label for="sa-setting-${saEsc(field.key)}">${saEsc(field.label)}</label>${field.help ? `<p>${saEsc(field.help)}</p>` : ""}</div>
        <div class="sa-fc${field.type === "toggle" ? " sa-fc--toggle" : ""}">${saSettingControl(field)}${field.requires_restart ? '<span class="sa-restart">Restart needed</span>' : ""}${saNumberLimits(field) ? `<span class="sa-limits">${saNumberLimits(field)}</span>` : ""}</div>
      </div>`).join("")}
    </div>`).join("");
  saSettingsBar();
}

const saSettingsChanged = () => SA.settings.schema.filter(field => String(SA.settings.draft[field.key] ?? "") !== String(SA.settings.saved[field.key] ?? ""));
function saSettingsBar() {
  const changed = saSettingsChanged();
  saById("sa-settings-bar").hidden = !changed.length;
  saById("sa-settings-count").textContent = `${saPlural(changed.length, "unsaved change")}`;
  saById("sa-settings-restart").hidden = !changed.some(field => field.requires_restart);
  saSetDirty("settings", changed.length > 0);
}

saById("superadmin-settings-groups").addEventListener("input", event => {
  const key = event.target.dataset.key;
  if (!key) return;
  SA.settings.draft[key] = event.target.type === "checkbox" ? event.target.checked : event.target.value;
  event.target.classList.remove("is-bad");
  saSettingsBar();
});
saById("superadmin-settings-groups").addEventListener("change", event => {
  if (event.target.tagName === "SELECT" && event.target.dataset.key) {
    SA.settings.draft[event.target.dataset.key] = event.target.value;
    saSettingsBar();
  }
});
saById("sa-settings-discard").addEventListener("click", () => {
  SA.settings.draft = { ...SA.settings.saved };
  saMessage("superadmin-settings-message");
  renderSuperadminSettings();
});
saById("superadmin-settings-save-btn").addEventListener("click", async () => {
  const changed = saSettingsChanged();
  if (!changed.length) return;
  const updates = {};
  let firstBad = null;
  changed.forEach(field => {
    let value = SA.settings.draft[field.key];
    if (field.type === "number") {
      const num = Number(value);
      const bad = String(value).trim() === "" || !Number.isFinite(num) || (field.min !== undefined && num < field.min)
        || (field.max !== undefined && num > field.max) || (field.integer && !Number.isInteger(num));
      if (bad) {
        const input = saById(`sa-setting-${field.key}`);
        input?.classList.add("is-bad");
        firstBad ||= { input, field };
        return;
      }
      value = num;
    }
    updates[field.key] = value;
  });
  if (firstBad) {
    saMessage("superadmin-settings-message", `Check “${firstBad.field.label}”. ${saNumberLimits(firstBad.field) || "Enter a number."}`, "error");
    firstBad.input?.focus();
    return;
  }
  const button = saById("superadmin-settings-save-btn");
  button.disabled = true;
  button.textContent = "Saving…";
  try {
    const data = await saApi("/superadmin/settings/values", { method: "POST", json: { updates } });
    Object.assign(SA.settings.saved, updates);
    SA.settings.draft = { ...SA.settings.saved };
    saMessage("superadmin-settings-message");
    renderSuperadminSettings();
    showPageToast(data.restart_required?.length ? "Settings saved. Restart NAVIKA to apply the marked changes." : "Settings saved");
    await applySiteSettings();
  } catch (err) {
    saMessage("superadmin-settings-message", err.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = "Save settings";
  }
});

// ==================== User access ====================
async function loadSuperadminUsers() {
  try {
    const data = await saApi("/admin/users/list", { method: "POST" });
    SA.users = Array.isArray(data.users) ? data.users : [];
    SA.loaded.users = true;
    saMessage("superadmin-users-message");
    renderSuperadminUsers();
  } catch (err) {
    if (!SA.loaded.users) saById("superadmin-users-list").innerHTML = "";
    saMessage("superadmin-users-message", `Accounts could not be loaded: ${err.message}`, "error");
  }
}

function renderSuperadminUsers() {
  const users = SA.users;
  const admins = users.filter(user => isAdministrator(user.role)).length;
  const shipSuperAdmins = users.filter(user => user.role === "ship_superadmin").length;
  saById("superadmin-users-total").textContent = String(users.length);
  saById("superadmin-users-shipsa").textContent = String(shipSuperAdmins);
  saById("superadmin-users-admin").textContent = String(admins - shipSuperAdmins);
  saById("superadmin-users-standard").textContent = String(users.length - admins);
  const query = saById("superadmin-user-search").value.trim().toLowerCase();
  const visible = users.filter(user => `${user.full_name || ""} ${user.username} ${ROLE_LABELS[user.role] || ""}`.toLowerCase().includes(query));
  saById("superadmin-users-list").innerHTML = visible.length ? `<div class="sa-table-wrap"><table class="sa-table">
    <thead><tr><th>Name</th><th>Username</th><th>Access level</th><th>Permissions</th><th><span class="sr-only">Actions</span></th></tr></thead>
    <tbody>${visible.map(user => {
      const isAdmin = isAdministrator(user.role);
      const lastAdmin = (isAdmin && admins < 2) || (user.role === "ship_superadmin" && shipSuperAdmins < 2);
      const protectedByPlatform = currentUser?.role === "ship_superadmin" && user.role === "ship_superadmin";
      const perms = (user.permissions || []).filter(p => SA_PERMISSIONS[p]);
      return `<tr>
        <td><b>${saEsc(user.full_name || "—")}</b></td>
        <td class="sa-mono">${saEsc(user.username)}</td>
        <td><span class="sa-chip${user.role === "ship_superadmin" ? " sa-chip--green" : ""}">${saEsc(ROLE_LABELS[user.role] || "Technician")}</span></td>
        <td>${isAdmin ? '<span class="sa-chip sa-chip--green">All permissions</span>' : perms.length ? perms.map(p => `<span class="sa-chip sa-chip--grey">${SA_PERMISSIONS[p]}</span>`).join("") : '<span class="sa-hint">None</span>'}</td>
        <td>${protectedByPlatform ? '<span class="sa-hint">Managed by Platform Admin</span>' : `<div class="sa-actions"><button type="button" class="wp-btn wp-btn--sm" data-user-edit="${saEsc(user.username)}" aria-label="Edit ${saEsc(user.username)}">${SA_SVG.edit}Edit</button><button type="button" class="wp-btn wp-btn--sm sa-btn-danger" data-user-remove="${saEsc(user.username)}" aria-label="Remove ${saEsc(user.username)}" ${lastAdmin ? `disabled title="${user.role === "ship_superadmin" ? "The last Ship Super Admin cannot be removed" : "The last administrator cannot be removed"}"` : ""}>Remove</button></div>`}</td>
      </tr>`;
    }).join("")}</tbody></table></div>`
    : `<div class="sa-empty"><b>${users.length ? "No account matches your search" : "No accounts yet"}</b>${users.length ? "Try another name or username." : "Use “New account” to create the first sign-in."}</div>`;
}

saById("superadmin-user-search").addEventListener("input", renderSuperadminUsers);
saById("superadmin-users-refresh-btn").addEventListener("click", async () => {
  await loadSuperadminUsers();
  if (SA.loaded.users) showPageToast("Accounts are up to date");
});
saById("superadmin-users-list").addEventListener("click", event => {
  const edit = event.target.closest("[data-user-edit]");
  const remove = event.target.closest("[data-user-remove]");
  if (edit) openSuperadminUserDialog(SA.users.find(user => user.username === edit.dataset.userEdit));
  if (remove) superadminRemoveUser(remove.dataset.userRemove);
});
saById("superadmin-user-new-btn").addEventListener("click", () => openSuperadminUserDialog(null));

const saUserDialog = saById("sa-user-dialog");
function openSuperadminUserDialog(user) {
  SA.editingUser = user || null;
  const editing = Boolean(user);
  saById("sa-user-title").textContent = editing ? "Edit account" : "New account";
  saById("sa-user-help").textContent = editing ? "Change the role, name or permissions. Leave the password blank to keep it." : "Create a sign-in for a technician, administrator or the ship's Ship Super Admin.";
  saById("sa-user-name").value = user?.full_name || "";
  saById("sa-user-username").value = user?.username || "";
  saById("sa-user-username").disabled = editing;
  const shipAdminRole = saById("sa-user-role").querySelector('option[value="ship_superadmin"]');
  if (shipAdminRole) shipAdminRole.hidden = currentUser?.role === "ship_superadmin";
  saById("sa-user-role").value = user?.role === "ship_superadmin" && currentUser?.role === "ship_superadmin"
    ? "user" : ["admin", "ship_superadmin"].includes(user?.role) ? user.role : "user";
  saById("sa-user-password").value = "";
  saById("sa-user-password-label").innerHTML = editing ? "Reset password <span>(optional)</span>" : "Password <span>(8+ characters)</span>";
  saById("sa-user-password").placeholder = editing ? "Leave blank to keep it" : "";
  const perms = new Set(user?.permissions || []);
  saUserDialog.querySelectorAll("#sa-user-perms input").forEach(input => { input.checked = perms.has(input.value); });
  saById("sa-user-save").textContent = editing ? "Save changes" : "Create account";
  saUserDialog.querySelectorAll(".sa-input").forEach(input => input.classList.remove("is-bad"));
  saMessage("sa-user-message");
  saSyncUserRole();
  saUserDialog.showModal();
  saById("sa-user-name").focus();
}
function saSyncUserRole() {
  const admin = isAdministrator(saById("sa-user-role").value);
  saById("sa-user-perms").hidden = admin;
  saById("sa-user-admin-note").hidden = !admin;
}
saById("sa-user-role").addEventListener("change", saSyncUserRole);
saUserDialog.addEventListener("input", event => event.target.classList?.remove("is-bad"));

saById("sa-user-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (saUserDialog.dataset.busy) return;
  const editing = SA.editingUser;
  const fullName = saById("sa-user-name").value.trim();
  const username = saById("sa-user-username").value.trim();
  const role = saById("sa-user-role").value;
  const password = saById("sa-user-password").value;
  const bad = (id, text) => { saById(id).classList.add("is-bad"); saById(id).focus(); saMessage("sa-user-message", text, "error"); };
  if (!fullName) return bad("sa-user-name", "Enter a display name.");
  if (!editing) {
    if (!/^[a-z0-9._-]{3,}$/i.test(username)) return bad("sa-user-username", "Username: at least 3 letters, numbers, dots, dashes or underscores.");
    if (SA.users.some(user => user.username.toLowerCase() === username.toLowerCase())) return bad("sa-user-username", "That username is already in use.");
    if (password.length < 8) return bad("sa-user-password", "Password must be at least 8 characters.");
  } else if (password && password.length < 8) {
    return bad("sa-user-password", "Password must be at least 8 characters.");
  }
  const permissions = isAdministrator(role) ? [] : [...saUserDialog.querySelectorAll("#sa-user-perms input:checked")].map(input => input.value);
  const button = saById("sa-user-save");
  const label = button.textContent;
  saDialogBusy(saUserDialog, true);
  button.textContent = editing ? "Saving…" : "Creating…";
  saMessage("sa-user-message");
  try {
    if (editing) {
      const updatePath = currentUser?.role === "ship_superadmin" ? "/admin/users/update" : "/superadmin/users/update";
      await saApi(updatePath, { method: "POST", json: { target_username: editing.username, full_name: fullName, role, permissions, password } });
    } else {
      await saApi("/admin/users/add", { method: "POST", json: { username, password, full_name: fullName, role, permissions } });
    }
    saDialogBusy(saUserDialog, false);
    saUserDialog.close();
    showPageToast(editing ? "Account updated" : `Account created: ${username} can sign in now`);
    loadSuperadminUsers();
  } catch (err) {
    saDialogBusy(saUserDialog, false);
    saMessage("sa-user-message", err.message, "error");
  } finally {
    button.textContent = label;
  }
});

async function superadminRemoveUser(username) {
  const user = SA.users.find(item => item.username === username);
  if (!user) return;
  const removed = await saConfirm({
    eyebrow: "Access governance", title: "Remove account",
    text: `Remove ${user.full_name || user.username} (${user.username})? They will no longer be able to sign in. This is recorded in the audit log.`,
    confirm: "Remove account", cancel: "Keep account", danger: true,
    action: () => saApi("/admin/users/delete", { method: "POST", json: { target_username: username } }),
  });
  if (!removed) return;
  showPageToast("Account removed");
  loadSuperadminUsers();
}

// ==================== Fault catalog ====================
// A fixed answer is "opening lines, STEP 1. …, STEP 2. …, closing lines".
// It is edited as a list of steps only when rebuilding it gives back the
// exact same text; anything else is edited as plain text, so a save never
// changes an answer the editor did not understand.
function saParseAnswer(text) {
  const lines = String(text || "").split("\n");
  const first = lines.findIndex(line => /^STEP 1\. /.test(line));
  if (first < 0) return null;
  const steps = [];
  let index = first;
  while (index < lines.length) {
    const match = lines[index].match(/^STEP (\d+)\. (.*)$/);
    if (!match || Number(match[1]) !== steps.length + 1) break;
    steps.push(match[2]);
    index += 1;
  }
  const parsed = { intro: lines.slice(0, first).join("\n"), steps, outro: lines.slice(index).join("\n") };
  return saComposeAnswer(parsed) === text ? parsed : null;
}
function saComposeAnswer({ intro, steps, outro }) {
  return [intro, ...steps.map((step, index) => `STEP ${index + 1}. ${step}`), outro].filter(part => part !== "").join("\n");
}
const saStepCount = fault => (String(fault.fixed_answer || "").match(/^STEP \d+\. /gm) || []).length;

async function loadSuperadminFaults() {
  try {
    const data = await saApi("/superadmin/faults");
    SA.faults = data.faults || [];
    SA.loaded.faults = true;
    const select = saById("sa-fault-subsystem");
    const current = select.value;
    const subsystems = [...new Set(SA.faults.map(fault => fault.subsystem).filter(Boolean))].sort();
    select.innerHTML = '<option value="">All subsystems</option>' + subsystems.map(code => `<option ${code === current ? "selected" : ""}>${saEsc(code)}</option>`).join("");
    renderSuperadminFaults();
  } catch (err) {
    saById("superadmin-faults-list").innerHTML = `<div class="sa-empty"><b>Faults could not be loaded</b>${saEsc(err.message)}</div>`;
  }
}

function renderSuperadminFaults() {
  const query = saById("sa-fault-search").value.trim().toLowerCase();
  const subsystem = saById("sa-fault-subsystem").value;
  const list = SA.faults.filter(fault => (!subsystem || fault.subsystem === subsystem)
    && (!query || `${fault.fault_id} ${fault.fault_name} ${fault.subsystem} ${fault.subsystem_full}`.toLowerCase().includes(query)));
  saById("sa-fault-count").textContent = `${list.length} of ${saPlural(SA.faults.length, "fault")}`;
  saById("superadmin-faults-list").innerHTML = list.length ? `<div class="sa-table-wrap"><table class="sa-table">
    <thead><tr><th>Fault ID</th><th>Name</th><th>Subsystem</th><th>Steps</th><th><span class="sr-only">Actions</span></th></tr></thead>
    <tbody>${list.map(fault => `<tr>
      <td class="sa-mono">${saEsc(fault.fault_id)}</td>
      <td><b>${saEsc(fault.fault_name || "Untitled fault")}</b>${fault.criticality === "CRITICAL" ? ' <span class="sa-chip sa-chip--red">Critical</span>' : ""}</td>
      <td><span class="sa-chip">${saEsc(fault.subsystem || "—")}</span></td>
      <td>${saStepCount(fault)}</td>
      <td><div class="sa-actions"><button type="button" class="wp-btn wp-btn--sm" data-fault-edit="${saEsc(fault.fault_id)}" aria-label="Edit ${saEsc(fault.fault_id)}">${SA_SVG.edit}Edit</button></div></td>
    </tr>`).join("")}</tbody></table></div>`
    : `<div class="sa-empty"><b>${SA.faults.length ? "No fault matches" : "No faults yet"}</b>${SA.faults.length ? "Try another word or subsystem." : "Use “New fault” to add the first approved answer."}</div>`;
}
saById("sa-fault-search").addEventListener("input", renderSuperadminFaults);
saById("sa-fault-subsystem").addEventListener("change", renderSuperadminFaults);
saById("superadmin-faults-list").addEventListener("click", event => {
  const button = event.target.closest("[data-fault-edit]");
  if (button) openSuperadminFaultDialog(SA.faults.find(fault => fault.fault_id === button.dataset.faultEdit));
});
saById("superadmin-fault-new-btn").addEventListener("click", () => openSuperadminFaultDialog(null));

const saFaultDialog = saById("sa-fault-dialog");
function openSuperadminFaultDialog(fault) {
  SA.fault = fault || null;
  const parsed = fault ? saParseAnswer(fault.fixed_answer) : { intro: "", steps: [""], outro: "" };
  SA.faultMode = parsed ? "steps" : "text";
  SA.faultSteps = parsed ? [...parsed.steps] : [];
  const subsystems = [...new Set(SA.faults.map(item => item.subsystem).filter(Boolean))].sort();
  // A stored fault without a criticality keeps none unless one is chosen.
  const crit = fault ? (fault.criticality ?? "") : "NORMAL";
  const critOptions = [...new Set([...(crit === "" ? [""] : []), "NORMAL", "CRITICAL", crit])];
  saById("sa-fault-title").textContent = fault ? "Edit fault" : "New fault";
  saById("superadmin-fault-save-btn").textContent = fault ? "Save changes" : "Create fault";
  const del = saById("superadmin-fault-delete-btn");
  del.hidden = !fault;
  del.classList.remove("is-confirm");
  del.textContent = "Delete fault";
  saById("sa-fault-body").innerHTML = `
    <div class="sa-grid">
      <div class="sa-field"><label for="sf-fault-id">Fault ID</label><input class="sa-input sa-mono" id="sf-fault-id" value="${saEsc(fault?.fault_id || "")}" ${fault ? "disabled" : ""} placeholder="e.g. aag_025" autocomplete="off" autocapitalize="none" spellcheck="false"></div>
      <div class="sa-field"><label for="sf-subsystem">Subsystem</label><input class="sa-input" id="sf-subsystem" list="sf-subsystem-list" value="${saEsc(fault?.subsystem || "")}" placeholder="e.g. AAG" autocomplete="off"><datalist id="sf-subsystem-list">${subsystems.map(code => `<option value="${saEsc(code)}">`).join("")}</datalist></div>
      <div class="sa-field sa-wide"><label for="sf-fault-name">Fault name</label><input class="sa-input" id="sf-fault-name" value="${saEsc(fault?.fault_name || "")}" autocomplete="off"></div>
      <div class="sa-field"><label for="sf-subsystem-full">Subsystem full name</label><input class="sa-input" id="sf-subsystem-full" value="${saEsc(fault?.subsystem_full || "")}" autocomplete="off"></div>
      <div class="sa-field"><label for="sf-criticality">Criticality</label><select class="sa-input" id="sf-criticality">${critOptions.map(value => `<option value="${saEsc(value)}" ${value === crit ? "selected" : ""}>${value ? saEsc(value) : "Not set"}</option>`).join("")}</select></div>
      <div class="sa-field sa-wide"><label for="sf-related-alarm">Related alarm <span>(optional)</span></label><input class="sa-input" id="sf-related-alarm" value="${saEsc(fault?.related_alarm || "")}" autocomplete="off"></div>
    </div>
    <div id="sf-answer"></div>
    <details class="sa-details"><summary>Matching and translation</summary><div>
      <div class="sa-field"><span class="sa-label" id="sf-keywords-label">Trigger keywords <span>(press Enter to add)</span></span>${saChipBox("sf-keywords", fault?.trigger_keywords || [], "Add a keyword…")}</div>
      <div class="sa-field"><label for="sf-example-phrasings">Example phrasings <span>(one per line)</span></label><textarea class="sa-input" id="sf-example-phrasings" rows="3">${saEsc((fault?.example_phrasings || []).join("\n"))}</textarea></div>
      <div class="sa-field"><label for="sf-fixed-answer-hi">Hindi / Hinglish answer <span>(optional, returned as written)</span></label><textarea class="sa-input" id="sf-fixed-answer-hi" rows="6">${saEsc(fault?.fixed_answer_hi || "")}</textarea></div>
      <div class="sa-field"><label for="sf-animation-trigger">Animation trigger <span>(Quest guide)</span></label><input class="sa-input sa-mono" id="sf-animation-trigger" value="${saEsc(fault?.animation_trigger || "")}" autocomplete="off" spellcheck="false"></div>
    </div></details>
    <div class="sa-message" id="superadmin-fault-message" role="alert"></div>`;
  saRenderFaultAnswer(parsed ? { intro: parsed.intro, outro: parsed.outro } : { text: fault?.fixed_answer || "" });
  saFaultDialog.showModal();
  (fault ? saById("sf-fault-name") : saById("sf-fault-id")).focus();
}

function saRenderFaultAnswer({ intro = "", outro = "", text = "" }) {
  const box = saById("sf-answer");
  if (SA.faultMode === "text") {
    const canSplit = Boolean(saParseAnswer(text));
    box.innerHTML = `<div class="sa-section-title"><span>Fixed answer</span>${canSplit ? '<button type="button" class="sa-link" data-answer-mode="steps">Edit as steps</button>' : '<span class="sa-hint">Edited as text: it does not follow the STEP 1, STEP 2 layout.</span>'}</div>
      <textarea class="sa-input" id="sf-fixed-answer" rows="12" aria-label="Fixed answer">${saEsc(text)}</textarea>`;
    return;
  }
  box.innerHTML = `<div class="sa-section-title"><label for="sf-intro">Opening lines <span class="sa-hint">(title and reason, shown before the steps)</span></label><button type="button" class="sa-link" data-answer-mode="text">Edit as plain text</button></div>
    <textarea class="sa-input" id="sf-intro" rows="2">${saEsc(intro)}</textarea>
    <div class="sa-section-title"><span>Steps</span><span class="sa-hint" id="sf-step-count"></span></div>
    <div class="sa-steps" id="sf-steps"></div>
    <div class="sa-row sa-row--actions" style="margin-top:10px"><button type="button" class="wp-btn wp-btn--sm" data-step-add>${SA_SVG.plus}Add step</button></div>
    <div class="sa-section-title"><label for="sf-outro">Closing lines <span class="sa-hint">(safety warnings and tools, shown after the steps)</span></label></div>
    <textarea class="sa-input" id="sf-outro" rows="3">${saEsc(outro)}</textarea>`;
  saRenderSteps();
}

function saRenderSteps(focusIndex = -1) {
  const list = saById("sf-steps");
  if (!list) return;
  list.innerHTML = SA.faultSteps.map((step, index) => `<div class="sa-step"><i>${index + 1}</i>
    <textarea class="sa-input" data-step="${index}" rows="2" aria-label="Step ${index + 1}">${saEsc(step)}</textarea>
    <div class="sa-step-tools"><button type="button" class="wp-ib" data-step-up="${index}" aria-label="Move step ${index + 1} up" ${index ? "" : "disabled"}>${SA_SVG.up}</button><button type="button" class="wp-ib" data-step-down="${index}" aria-label="Move step ${index + 1} down" ${index < SA.faultSteps.length - 1 ? "" : "disabled"}>${SA_SVG.down}</button><button type="button" class="wp-ib wp-ib--danger" data-step-remove="${index}" aria-label="Remove step ${index + 1}" ${SA.faultSteps.length > 1 ? "" : "disabled"}>${SA_SVG.x}</button></div>
  </div>`).join("");
  saById("sf-step-count").textContent = saPlural(SA.faultSteps.length, "step");
  if (focusIndex >= 0) list.querySelector(`[data-step="${focusIndex}"]`)?.focus();
}

function saCurrentAnswer() {
  if (SA.faultMode === "text") return saById("sf-fixed-answer").value;
  return saComposeAnswer({ intro: saById("sf-intro").value, steps: SA.faultSteps.map(step => step.replace(/\r?\n/g, " ")).filter(step => step.trim()), outro: saById("sf-outro").value });
}

saById("sa-fault-body").addEventListener("input", event => {
  const index = event.target.dataset.step;
  if (index !== undefined) SA.faultSteps[Number(index)] = event.target.value;
  event.target.classList?.remove("is-bad");
});
saById("sa-fault-body").addEventListener("click", event => {
  const target = event.target.closest("button");
  if (!target) return;
  const data = target.dataset;
  if (data.answerMode === "text") {
    const text = saCurrentAnswer();
    SA.faultMode = "text";
    saRenderFaultAnswer({ text });
  } else if (data.answerMode === "steps") {
    const parsed = saParseAnswer(saById("sf-fixed-answer").value);
    if (!parsed) return;
    SA.faultMode = "steps";
    SA.faultSteps = [...parsed.steps];
    saRenderFaultAnswer(parsed);
  } else if (data.stepAdd !== undefined) {
    SA.faultSteps.push("");
    saRenderSteps(SA.faultSteps.length - 1);
  } else if (data.stepUp !== undefined) {
    const i = Number(data.stepUp);
    [SA.faultSteps[i - 1], SA.faultSteps[i]] = [SA.faultSteps[i], SA.faultSteps[i - 1]];
    saRenderSteps(i - 1);
  } else if (data.stepDown !== undefined) {
    const i = Number(data.stepDown);
    [SA.faultSteps[i + 1], SA.faultSteps[i]] = [SA.faultSteps[i], SA.faultSteps[i + 1]];
    saRenderSteps(i + 1);
  } else if (data.stepRemove !== undefined) {
    SA.faultSteps.splice(Number(data.stepRemove), 1);
    saRenderSteps(Math.min(Number(data.stepRemove), SA.faultSteps.length - 1));
  }
});

saById("sa-fault-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (saFaultDialog.dataset.busy) return;
  const original = SA.fault;
  const faultId = (saById("sf-fault-id").value || "").trim();
  const bad = (id, text) => { saById(id)?.classList.add("is-bad"); saById(id)?.focus(); saMessage("superadmin-fault-message", text, "error"); };
  if (!original) {
    if (!/^[A-Za-z0-9_]+$/.test(faultId)) return bad("sf-fault-id", "Fault ID: letters, numbers and underscores.");
    if (SA.faults.some(fault => fault.fault_id === faultId)) return bad("sf-fault-id", "That fault ID already exists.");
  }
  const subsystem = saById("sf-subsystem").value.trim();
  const name = saById("sf-fault-name").value.trim();
  if (!subsystem) return bad("sf-subsystem", "Enter a subsystem.");
  if (!name) return bad("sf-fault-name", "Enter a fault name.");
  if (SA.faultMode === "steps" && !SA.faultSteps.some(step => step.trim())) {
    saMessage("superadmin-fault-message", "Add at least one step.", "error");
    saById("sf-steps").querySelector("textarea")?.focus();
    return;
  }
  const answer = saCurrentAnswer();
  if (!answer.trim()) return bad("sf-fixed-answer", "Enter the fixed answer.");
  const hindi = saById("sf-fixed-answer-hi").value;
  // Start from the stored record so fields this form does not show are kept.
  const fault = {
    ...(original || {}),
    fault_id: original ? original.fault_id : faultId,
    fault_name: name,
    subsystem,
    subsystem_full: saById("sf-subsystem-full").value.trim(),
    related_alarm: saById("sf-related-alarm").value.trim(),
    trigger_keywords: saChipValues("sf-keywords"),
    example_phrasings: saById("sf-example-phrasings").value.split("\n").map(line => line.trim()).filter(Boolean),
    fixed_answer: answer,
    animation_trigger: saById("sf-animation-trigger").value.trim(),
  };
  if (hindi || (original && "fixed_answer_hi" in original)) fault.fixed_answer_hi = hindi;
  const criticality = saById("sf-criticality").value;
  if (criticality) fault.criticality = criticality; else delete fault.criticality;
  const button = saById("superadmin-fault-save-btn");
  const label = button.textContent;
  saDialogBusy(saFaultDialog, true);
  button.textContent = "Saving…";
  saMessage("superadmin-fault-message");
  try {
    await saApi("/superadmin/faults", { method: "POST", json: { fault } });
    saDialogBusy(saFaultDialog, false);
    saFaultDialog.close();
    showPageToast(`Fault saved: ${fault.fault_id}`);
    await loadSuperadminFaults();
  } catch (err) {
    saDialogBusy(saFaultDialog, false);
    saMessage("superadmin-fault-message", err.message, "error");
  } finally {
    button.textContent = label;
  }
});

saById("superadmin-fault-delete-btn").addEventListener("click", async event => {
  const button = event.currentTarget;
  const fault = SA.fault;
  if (!fault || saFaultDialog.dataset.busy) return;
  if (!button.classList.contains("is-confirm")) {
    // First press asks; the second press deletes.
    button.classList.add("is-confirm");
    button.textContent = "Confirm delete";
    saMessage("superadmin-fault-message", `Delete ${fault.fault_id}? NAVIKA will stop returning this answer.`, "error");
    return;
  }
  saDialogBusy(saFaultDialog, true);
  button.textContent = "Deleting…";
  try {
    await saApi("/superadmin/faults/" + encodeURIComponent(fault.fault_id), { method: "DELETE" });
    saDialogBusy(saFaultDialog, false);
    saFaultDialog.close();
    showPageToast(`Fault deleted: ${fault.fault_id}`);
    await loadSuperadminFaults();
  } catch (err) {
    saDialogBusy(saFaultDialog, false);
    button.textContent = "Confirm delete";
    saMessage("superadmin-fault-message", err.message, "error");
  }
});

saById("superadmin-reingest-btn").addEventListener("click", async () => {
  const run = await saConfirm({
    eyebrow: "Knowledge base", title: "Rebuild the fault catalog?",
    text: "This re-runs the Excel ingestion pipeline from Consolidated_Faults.xlsx and reloads the fault router. It can take several minutes; keep this window open.",
    confirm: "Run re-ingest",
  });
  if (!run) return;
  const button = saById("superadmin-reingest-btn");
  button.disabled = true;
  button.classList.add("is-busy");
  saMessage("superadmin-reingest-message", "Running… this can take several minutes.");
  saById("superadmin-reingest-output").hidden = true;
  try {
    const res = await fetch(API_BASE + "/superadmin/faults/reingest", { method: "POST", headers: authHeaders() });
    if (handleUnauthorized(res)) return;
    const data = await res.json();
    saMessage("superadmin-reingest-message", data.message || (data.success ? "Done" : "Re-ingestion failed"), data.success ? "success" : "error");
    if (data.output) {
      saById("superadmin-reingest-output").textContent = data.output;
      saById("superadmin-reingest-output").hidden = false;
    }
    if (data.success) await loadSuperadminFaults();
  } catch (err) {
    saMessage("superadmin-reingest-message", "Connection error: " + err.message, "error");
  } finally {
    button.disabled = false;
    button.classList.remove("is-busy");
  }
});

// ---- Chip box (keywords, tools): Enter or comma adds, × removes.
function saChipBox(id, values, placeholder) {
  return `<div class="sa-chipbox" id="${id}" data-chipbox>${values.map(value => saChip(value)).join("")}<input type="text" placeholder="${saEsc(placeholder)}" aria-label="${saEsc(placeholder.replace(/…$/, ""))}" autocomplete="off"></div>`;
}
const saChip = value => `<span class="sa-chip" data-value="${saEsc(value)}">${saEsc(value)}<button type="button" data-chip-remove aria-label="Remove ${saEsc(value)}">×</button></span>`;
const saChipValues = id => [...saById(id).querySelectorAll(".sa-chip")].map(chip => chip.dataset.value);
superadminPanel?.addEventListener("keydown", event => {
  const box = event.target.closest?.("[data-chipbox]");
  if (!box || event.target.tagName !== "INPUT") return;
  if (event.key === "Enter" || event.key === ",") {
    event.preventDefault();
    const value = event.target.value.trim().replace(/,$/, "");
    if (value && !saChipValuesOf(box).includes(value)) {
      event.target.insertAdjacentHTML("beforebegin", saChip(value));
      box.dispatchEvent(new CustomEvent("sa-chips", { bubbles: true }));
    }
    event.target.value = "";
  } else if (event.key === "Backspace" && !event.target.value) {
    const chips = box.querySelectorAll(".sa-chip");
    if (chips.length) { chips[chips.length - 1].remove(); box.dispatchEvent(new CustomEvent("sa-chips", { bubbles: true })); }
  }
});
const saChipValuesOf = box => [...box.querySelectorAll(".sa-chip")].map(chip => chip.dataset.value);
superadminPanel?.addEventListener("click", event => {
  const remove = event.target.closest("[data-chip-remove]");
  const box = event.target.closest("[data-chipbox]");
  if (remove && box) {
    remove.closest(".sa-chip").remove();
    box.dispatchEvent(new CustomEvent("sa-chips", { bubbles: true }));
    box.querySelector("input")?.focus();
  } else if (box && event.target === box) {
    box.querySelector("input")?.focus();
  }
});

// ==================== Reference content (forms over the JSON documents) ====================
// Each document is a set of sections. Lists of entries become collapsible
// forms (grouped by severity or category where the data has one), plain
// lists become numbered rows, and nested details become small form groups,
// so every field can be edited without touching JSON.
const SA_REF = {
  safety: {
    critical_warnings: { noun: "warning", title: "warning", sub: "category", group: "severity", order: ["CRITICAL", "HIGH", "MEDIUM", "LOW"],
      groupLabel: { CRITICAL: "Critical", HIGH: "High", MEDIUM: "Medium", LOW: "Low" }, colors: { CRITICAL: "#d6302a", HIGH: "#e07b12", MEDIUM: "#0f62d8", LOW: "#5d6f8b" },
      choices: { severity: ["CRITICAL", "HIGH", "MEDIUM", "LOW"] }, blank: { severity: "MEDIUM" } },
    safety_equipment_required: { noun: "item", title: "equipment", sub: "purpose" },
    first_aid_electric_shock: { noun: "step", title: "action" },
    general_safety_practices: { noun: "practice" },
  },
  tools: { tools: { noun: "tool", title: "name", sub: "specification", group: "category", blank: { quantity: "1" } }, notes: { noun: "note" } },
  specs: { subsystems: { noun: "subsystem", title: "full_name", sub: "subsystem" } },
  spares: {},
};
const SA_FIELD_LABELS = {
  warning: "Danger (warning text)", requirement: "What to do", additional_precaution: "Take care", usage: "Used for",
  name: "Name", mandatory_for: "Needed for", warning_id: "Warning ID", task_id: "Task ID",
};
const SA_ID_KEYS = ["warning_id", "id", "task_id", "part_number", "code", "step", "subsystem"];
const saIsObject = value => value && typeof value === "object" && !Array.isArray(value);
const saPathKey = path => JSON.stringify(path);
function saGet(root, path) { return path.reduce((node, key) => node?.[key], root); }
function saSet(root, path, value) { const parent = saGet(root, path.slice(0, -1)); parent[path[path.length - 1]] = value; }
function saBlankLike(value) {
  if (Array.isArray(value)) return [];
  if (saIsObject(value)) return Object.fromEntries(Object.entries(value).map(([key, inner]) => [key, saBlankLike(inner)]));
  if (typeof value === "number") return 0;
  if (typeof value === "boolean") return false;
  return "";
}
const saItemId = item => SA_ID_KEYS.find(key => item[key] !== undefined && item[key] !== "" && typeof item[key] !== "object");
function saItemTitle(item, cfg = {}) {
  if (cfg.title && item[cfg.title]) return String(item[cfg.title]);
  const key = ["name", "title", "task_name", "part_name", "description", "equipment", "action", "item"].find(k => typeof item[k] === "string" && item[k]);
  if (key) return item[key];
  const first = Object.values(item).find(value => typeof value === "string" && value);
  return first || "";
}
function saNextId(list, key) {
  let prefix = "", width = 3, max = 0, numeric = false;
  list.forEach(item => {
    const value = item[key];
    if (typeof value === "number") { numeric = true; max = Math.max(max, value); return; }
    const match = String(value ?? "").match(/^(.*?)(\d+)$/);
    if (match) { prefix = match[1]; width = match[2].length; max = Math.max(max, Number(match[2])); }
  });
  return numeric ? max + 1 : prefix ? prefix + String(max + 1).padStart(width, "0") : "";
}

async function loadSuperadminReference(key) {
  const body = saById("sa-ref-body");
  body.innerHTML = '<div class="wp-empty">Loading document…</div>';
  saMessage("superadmin-reference-message");
  try {
    const data = await saApi("/superadmin/reference/" + encodeURIComponent(key));
    const doc = data.content;
    SA.ref = { key, doc, original: JSON.stringify(doc), section: null, open: new Set(), json: false, query: "", confirmDel: null };
    SA.ref.section = Object.keys(doc).find(k => typeof doc[k] === "object" && doc[k] !== null) || null;
    SA.loaded.reference = true;
    saById("superadmin-reference-select").value = key;
    saSetDirty("reference", false);
    renderSuperadminReference();
  } catch (err) {
    body.innerHTML = "";
    saMessage("superadmin-reference-message", `The document could not be loaded: ${err.message}`, "error");
  }
}

function saRefDirtyCheck() { saSetDirty("reference", JSON.stringify(SA.ref.doc) !== SA.ref.original); }

function renderSuperadminReference() {
  const { doc, json } = SA.ref;
  const body = saById("sa-ref-body");
  saById("sa-ref-json").querySelector("span").textContent = json ? "Back to editor" : "View as JSON";
  if (!doc) return;
  if (json) {
    body.innerHTML = `<div class="sa-row"><span class="sa-hint">Read-only preview of what will be saved.</span><button type="button" class="wp-btn wp-btn--sm" data-ref-copy>Copy JSON</button></div><pre class="sa-json">${saEsc(JSON.stringify(doc, null, 2))}</pre>`;
    return;
  }
  const meta = Object.keys(doc).filter(key => doc[key] === null || typeof doc[key] !== "object");
  const sections = Object.keys(doc).filter(key => doc[key] !== null && typeof doc[key] === "object");
  body.innerHTML = `
    ${meta.length ? `<div class="sa-meta">${meta.map(key => saFieldHtml([key], doc[key], key)).join("")}</div>` : ""}
    ${sections.length > 1 ? `<div class="sa-tabs" role="tablist" aria-label="Document sections">${sections.map(key => {
      const value = doc[key];
      const count = Array.isArray(value) ? value.length : Object.keys(value).length;
      const active = key === SA.ref.section;
      return `<button type="button" role="tab" aria-selected="${active}" class="${active ? "is-active" : ""}" data-ref-section="${saEsc(key)}">${saEsc(saHuman(key))}<i>${count}</i></button>`;
    }).join("")}</div>` : ""}
    <div id="sa-ref-section">${SA.ref.section ? saSectionHtml(SA.ref.section) : '<div class="sa-empty"><b>Nothing to edit here</b></div>'}</div>`;
}

function saSectionHtml(key) {
  const value = SA.ref.doc[key];
  const cfg = (SA_REF[SA.ref.key] || {})[key] || {};
  if (Array.isArray(value) && value.every(saIsObject)) {
    const noun = cfg.noun || "entry";
    return `<div class="sa-row"><label class="wp-search"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg><input id="sa-ref-search" type="search" value="${saEsc(SA.ref.query)}" placeholder="Search ${saEsc(noun)}s" aria-label="Search ${saEsc(noun)}s" autocomplete="off"></label><button type="button" class="wp-btn" data-list-add="${saEsc(saPathKey([key]))}" ${value.length || cfg.template ? "" : "disabled"}>${SA_SVG.plus}Add ${saEsc(noun)}</button></div>
      <div id="sa-ref-items">${saItemsHtml([key], cfg)}</div>`;
  }
  if (Array.isArray(value)) return saStringListHtml([key], value, cfg.noun || "line");
  return `<div class="sa-grid">${Object.entries(value).map(([inner, innerValue]) => saFieldHtml([key, inner], innerValue, inner, cfg)).join("")}</div>`;
}

// Collapsible list of entries; grouped when the section has a group field.
function saItemsHtml(path, cfg = {}) {
  const list = saGet(SA.ref.doc, path);
  const query = path.length === 1 ? SA.ref.query.trim().toLowerCase() : "";
  const indexed = list.map((item, index) => ({ item, index })).filter(({ item }) => !query || JSON.stringify(item).toLowerCase().includes(query));
  if (!list.length) return `<div class="sa-empty"><b>No ${saEsc(cfg.noun || "entrie")}s yet</b></div>`;
  if (!indexed.length) return `<div class="sa-empty"><b>Nothing matches</b>Clear the search or add a new ${saEsc(cfg.noun || "entry")}.</div>`;
  if (!cfg.group) return indexed.map(({ item, index }) => saItemHtml(path, item, index, cfg)).join("");
  const groups = [...(cfg.order || []), ...new Set(indexed.map(({ item }) => item[cfg.group] ?? ""))].filter((g, i, all) => all.indexOf(g) === i);
  return groups.map(group => {
    const items = indexed.filter(({ item }) => (item[cfg.group] ?? "") === group);
    if (!items.length) return "";
    const label = cfg.groupLabel?.[group] || group || "No " + saHuman(cfg.group).toLowerCase();
    return `<div class="sa-gh" style="--c:${cfg.colors?.[group] || "#0f62d8"}">${saEsc(label)}<small>${items.length}</small></div>` + items.map(({ item, index }) => saItemHtml(path, item, index, cfg)).join("");
  }).join("");
}

function saItemHtml(path, item, index, cfg) {
  const itemPath = [...path, index];
  const key = saPathKey(itemPath);
  const open = SA.ref.open.has(key);
  const idKey = saItemId(item);
  const title = saItemTitle(item, cfg);
  const sub = cfg.sub && item[cfg.sub] && cfg.sub !== cfg.title ? item[cfg.sub] : "";
  const confirming = SA.ref.confirmDel === key;
  return `<div class="sa-acc${open ? " is-open" : ""}">
    <button type="button" class="sa-acc-head" data-acc="${saEsc(key)}" aria-expanded="${open}">${idKey ? `<span class="sa-chip sa-chip--grey sa-mono">${saEsc(String(item[idKey]))}</span>` : ""}<span class="sa-acc-title" data-acc-title="${saEsc(key)}">${saEsc(title) || "<em>Untitled</em>"}${sub ? `<em>${saEsc(String(sub))}</em>` : ""}</span>${SA_SVG.chevron}</button>
    ${open ? `<div class="sa-acc-body"><div class="sa-grid">${Object.entries(item).map(([field, value]) => saFieldHtml([...itemPath, field], value, field, cfg)).join("")}</div>
      <div class="sa-acc-foot"><button type="button" class="wp-btn wp-btn--sm sa-btn-danger${confirming ? " is-confirm" : ""}" data-item-delete="${saEsc(key)}">${confirming ? "Confirm delete" : `Delete ${saEsc(cfg.noun || "entry")}`}</button></div></div>` : ""}
  </div>`;
}

function saStringListHtml(path, list, noun) {
  return `<div class="sa-strings">${list.map((value, index) => `<div class="sa-string"><i>${index + 1}</i><textarea class="sa-input" rows="${String(value).length > 90 ? 3 : 1}" data-ref-path="${saEsc(saPathKey([...path, index]))}" data-type="${typeof value}" aria-label="${saEsc(saHuman(noun))} ${index + 1}">${saEsc(String(value ?? ""))}</textarea><button type="button" class="wp-ib wp-ib--danger" data-string-remove="${saEsc(saPathKey([...path, index]))}" aria-label="Remove ${saEsc(noun)} ${index + 1}">${SA_SVG.x}</button></div>`).join("")}</div>
    <div class="sa-row sa-row--actions" style="margin-top:10px"><button type="button" class="wp-btn wp-btn--sm" data-string-add="${saEsc(saPathKey(path))}">${SA_SVG.plus}Add ${saEsc(noun)}</button></div>`;
}

// One field: inputs for text, numbers and yes/no; chips for short word
// lists; numbered rows for longer lists; a group for nested details.
function saFieldHtml(path, value, key, cfg = {}) {
  const id = "sa-ref-" + path.join("-").replace(/[^A-Za-z0-9_-]/g, "_");
  const label = SA_FIELD_LABELS[key] || saHuman(key);
  const pathAttr = saEsc(saPathKey(path));
  if (Array.isArray(value)) {
    if (value.every(saIsObject) && value.length) {
      return `<fieldset class="sa-nest sa-wide"><legend>${saEsc(label)} (${value.length})</legend><div>${saNestedItemsHtml(path)}</div></fieldset>`;
    }
    const short = value.every(item => typeof item === "string" && item.length <= 40);
    if (short) {
      return `<div class="sa-field sa-wide"><span class="sa-label">${saEsc(label)} <span>(press Enter to add)</span></span><div class="sa-chipbox" data-chipbox data-ref-chips="${pathAttr}">${value.map(saChip).join("")}<input type="text" placeholder="Add…" aria-label="Add to ${saEsc(label)}" autocomplete="off"></div></div>`;
    }
    return `<fieldset class="sa-nest sa-wide"><legend>${saEsc(label)}</legend>${saStringListHtml(path, value, "line")}</fieldset>`;
  }
  if (saIsObject(value)) {
    return `<fieldset class="sa-nest sa-wide"><legend>${saEsc(label)}</legend><div class="sa-grid">${Object.entries(value).map(([inner, innerValue]) => saFieldHtml([...path, inner], innerValue, inner, cfg)).join("")}</div></fieldset>`;
  }
  if (typeof value === "boolean") {
    return `<div class="sa-field"><span class="sa-label">${saEsc(label)}</span><label class="sa-switch"><input type="checkbox" id="${id}" data-ref-path="${pathAttr}" data-type="boolean" ${value ? "checked" : ""} aria-label="${saEsc(label)}"><span></span></label></div>`;
  }
  const choices = cfg.choices?.[key];
  if (choices) {
    return `<div class="sa-field"><label for="${id}">${saEsc(label)}</label><select class="sa-input" id="${id}" data-ref-path="${pathAttr}" data-type="string" data-regroup="1">${[...new Set([...choices, value])].map(choice => `<option ${choice === value ? "selected" : ""}>${saEsc(String(choice))}</option>`).join("")}</select></div>`;
  }
  if (typeof value === "number") {
    return `<div class="sa-field"><label for="${id}">${saEsc(label)}</label><input class="sa-input" type="number" step="any" id="${id}" data-ref-path="${pathAttr}" data-type="number" value="${value}"></div>`;
  }
  const text = value === null ? "" : String(value);
  const long = text.length > 70 || text.includes("\n");
  const wide = long || ["warning", "description", "usage", "details", "purpose", "requirement", "additional_precaution", "notes"].includes(key);
  return `<div class="sa-field${wide ? " sa-wide" : ""}"><label for="${id}">${saEsc(label)}</label>${long
    ? `<textarea class="sa-input" id="${id}" rows="3" data-ref-path="${pathAttr}" data-type="${value === null ? "null" : "string"}">${saEsc(text)}</textarea>`
    : `<input class="sa-input" id="${id}" data-ref-path="${pathAttr}" data-type="${value === null ? "null" : "string"}" value="${saEsc(text)}" autocomplete="off">`}</div>`;
}

// Nested lists of entries (for example spares inside a depot category).
function saNestedItemsHtml(path) {
  const list = saGet(SA.ref.doc, path);
  return list.map((item, index) => saItemHtml(path, item, index, {})).join("")
    + `<div class="sa-row sa-row--actions" style="margin-top:8px"><button type="button" class="wp-btn wp-btn--sm" data-list-add="${saEsc(saPathKey(path))}">${SA_SVG.plus}Add entry</button></div>`;
}

function saRefRerender(focusPath) {
  const scrollTop = superadminPanel.scrollTop;
  renderSuperadminReference();
  superadminPanel.scrollTop = scrollTop;
  if (focusPath) superadminPanel.querySelector(`[data-ref-path='${focusPath}']`)?.focus();
}

const saRefBody = saById("sa-ref-body");
saRefBody.addEventListener("input", event => {
  const target = event.target;
  if (target.id === "sa-ref-search") {
    SA.ref.query = target.value;
    const cfg = (SA_REF[SA.ref.key] || {})[SA.ref.section] || {};
    saById("sa-ref-items").innerHTML = saItemsHtml([SA.ref.section], cfg);
    return;
  }
  if (!target.dataset.refPath) return;
  const path = JSON.parse(target.dataset.refPath);
  const type = target.dataset.type;
  let value = target.type === "checkbox" ? target.checked : target.value;
  if (type === "number") {
    if (target.value.trim() === "" || !Number.isFinite(Number(target.value))) { target.classList.add("is-bad"); return; }
    value = Number(target.value);
  } else if (type === "null" && value === "") {
    value = null;
  }
  target.classList.remove("is-bad");
  saSet(SA.ref.doc, path, value);
  // Keep the collapsed heading in step with the title being typed.
  const itemKey = saPathKey(path.slice(0, -1));
  const heading = saRefBody.querySelector(`[data-acc-title='${itemKey}']`);
  if (heading && target.tagName !== "SELECT") {
    const cfg = path.length === 3 ? ((SA_REF[SA.ref.key] || {})[path[0]] || {}) : {};
    heading.firstChild.textContent = saItemTitle(saGet(SA.ref.doc, path.slice(0, -1)), cfg) || "Untitled";
  }
  saRefDirtyCheck();
});
saRefBody.addEventListener("change", event => {
  if (event.target.dataset.regroup) {
    saSet(SA.ref.doc, JSON.parse(event.target.dataset.refPath), event.target.value);
    saRefDirtyCheck();
    saRefRerender();
  }
});
saRefBody.addEventListener("sa-chips", event => {
  const box = event.target.closest("[data-ref-chips]");
  if (!box) return;
  saSet(SA.ref.doc, JSON.parse(box.dataset.refChips), saChipValuesOf(box));
  saRefDirtyCheck();
});
saRefBody.addEventListener("click", async event => {
  const button = event.target.closest("button");
  if (!button) return;
  const data = button.dataset;
  if (data.refSection) {
    SA.ref.section = data.refSection;
    SA.ref.query = "";
    SA.ref.confirmDel = null;
    renderSuperadminReference();
  } else if (data.acc) {
    if (SA.ref.open.has(data.acc)) SA.ref.open.delete(data.acc); else SA.ref.open.add(data.acc);
    SA.ref.confirmDel = null;
    saRefRerender();
    saRefBody.querySelector(`[data-acc='${data.acc}']`)?.focus();
  } else if (data.itemDelete) {
    if (SA.ref.confirmDel !== data.itemDelete) {
      SA.ref.confirmDel = data.itemDelete;
      saRefRerender();
      saRefBody.querySelector(`[data-item-delete='${data.itemDelete}']`)?.focus();
      return;
    }
    const path = JSON.parse(data.itemDelete);
    saGet(SA.ref.doc, path.slice(0, -1)).splice(path[path.length - 1], 1);
    SA.ref.confirmDel = null;
    SA.ref.open = new Set([...SA.ref.open].filter(key => !key.startsWith(saPathKey(path.slice(0, -1)).slice(0, -1))));
    saRefDirtyCheck();
    saRefRerender();
  } else if (data.listAdd) {
    const path = JSON.parse(data.listAdd);
    const list = saGet(SA.ref.doc, path);
    const cfg = path.length === 1 ? ((SA_REF[SA.ref.key] || {})[path[0]] || {}) : {};
    const template = cfg.template || (list.length ? saBlankLike(list[0]) : null);
    if (!template) return;
    const item = { ...template, ...(cfg.blank || {}) };
    const idKey = list.length ? saItemId(list[0]) : null;
    if (idKey && idKey !== "subsystem") item[idKey] = saNextId(list, idKey) || item[idKey];
    if (cfg.group && SA.ref.query === "" && item[cfg.group] === "" && list.length) item[cfg.group] = list[list.length - 1][cfg.group];
    list.push(item);
    const key = saPathKey([...path, list.length - 1]);
    SA.ref.open.add(key);
    SA.ref.query = "";
    saRefDirtyCheck();
    saRefRerender();
    saRefBody.querySelector(`[data-acc='${key}']`)?.closest(".sa-acc")?.querySelector("[data-ref-path]:not([type=number])")?.focus();
  } else if (data.stringAdd) {
    const path = JSON.parse(data.stringAdd);
    const list = saGet(SA.ref.doc, path);
    list.push("");
    saRefDirtyCheck();
    saRefRerender(saPathKey([...path, list.length - 1]));
  } else if (data.stringRemove) {
    const path = JSON.parse(data.stringRemove);
    saGet(SA.ref.doc, path.slice(0, -1)).splice(path[path.length - 1], 1);
    saRefDirtyCheck();
    saRefRerender();
  } else if (data.refCopy !== undefined) {
    try {
      await navigator.clipboard.writeText(JSON.stringify(SA.ref.doc, null, 2));
      showPageToast("JSON copied");
    } catch (_) {
      showPageToast("Copying is not available here. Select the text instead.");
    }
  }
});

saById("sa-ref-json").addEventListener("click", () => {
  if (!SA.ref.doc) return;
  SA.ref.json = !SA.ref.json;
  renderSuperadminReference();
});
saById("superadmin-reference-select").addEventListener("change", async event => {
  const key = event.target.value;
  if (SA.dirty.reference) {
    event.target.value = SA.ref.key;
    const discard = await saConfirm({ eyebrow: "Reference content", title: "Discard unsaved changes?", text: `Your changes to ${saById("superadmin-reference-select").selectedOptions[0].textContent} have not been saved.`, confirm: "Discard changes", cancel: "Keep editing", danger: true });
    if (!discard) return;
    saSetDirty("reference", false);
  }
  loadSuperadminReference(key);
});
saById("superadmin-reference-save-btn").addEventListener("click", async () => {
  if (!SA.ref.doc) return;
  const bad = saRefBody.querySelector(".is-bad");
  if (bad) {
    saMessage("superadmin-reference-message", "Fix the highlighted number before saving.", "error");
    bad.focus();
    return;
  }
  const button = saById("superadmin-reference-save-btn");
  button.disabled = true;
  button.textContent = "Saving…";
  try {
    await saApi("/superadmin/reference/" + encodeURIComponent(SA.ref.key), { method: "PUT", json: { content: SA.ref.doc } });
    SA.ref.original = JSON.stringify(SA.ref.doc);
    saSetDirty("reference", false);
    saMessage("superadmin-reference-message");
    showPageToast("Document saved");
  } catch (err) {
    saMessage("superadmin-reference-message", err.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = "Save document";
  }
});

// ==================== Maintenance task catalogue ====================
const SA_FREQ = [["daily", "Daily"], ["weekly", "Weekly"], ["monthly", "Monthly"], ["quarterly", "Quarterly"], ["half_yearly", "Half-yearly"], ["annual", "Annual"]];

async function loadSuperadminMaintenance(code) {
  const body = saById("sa-tasks-body");
  body.innerHTML = '<div class="wp-empty">Loading tasks…</div>';
  saMessage("superadmin-maintenance-message");
  try {
    const data = await saApi("/superadmin/maintenance/" + encodeURIComponent(code));
    const tasks = saIsObject(data.maintenance_tasks) ? data.maintenance_tasks : {};
    const keep = SA.tasks.code === code ? SA.tasks.freq : null;
    SA.tasks = { code, data: tasks, original: JSON.stringify(tasks), freq: keep || SA_FREQ.find(([key]) => tasks[key]?.length)?.[0] || "daily", open: null, confirmDel: null };
    SA.loaded.maintenance = true;
    saById("superadmin-maintenance-select").value = code;
    saSetDirty("maintenance", false);
    renderSuperadminTasks();
  } catch (err) {
    body.innerHTML = "";
    saMessage("superadmin-maintenance-message", `Tasks could not be loaded: ${err.message}`, "error");
  }
}

const saTaskList = freq => (Array.isArray(SA.tasks.data[freq]) ? SA.tasks.data[freq] : []);
function renderSuperadminTasks() {
  const { freq, code, open, confirmDel } = SA.tasks;
  const label = SA_FREQ.find(([key]) => key === freq)?.[1] || saHuman(freq);
  const list = saTaskList(freq);
  saById("sa-tasks-body").innerHTML = `
    <div class="sa-tabs" role="tablist" aria-label="Frequency">${SA_FREQ.map(([key, name]) => `<button type="button" role="tab" aria-selected="${key === freq}" class="${key === freq ? "is-active" : ""}" data-freq="${key}">${name}<i>${saTaskList(key).length}</i></button>`).join("")}</div>
    <div class="sa-row"><span class="sa-hint">${saPlural(list.length, "task")} · ${saEsc(label)}</span><span class="sa-foot-space"></span><button type="button" class="wp-btn" data-task-add>${SA_SVG.plus}Add task</button></div>
    ${list.length ? list.map((task, index) => {
      const isOpen = open === index;
      const known = ["task_id", "task_name", "description", "tools_required", "duration_minutes"];
      const extra = Object.keys(task).filter(key => !known.includes(key));
      return `<div class="sa-acc${isOpen ? " is-open" : ""}">
        <button type="button" class="sa-acc-head" data-task-toggle="${index}" aria-expanded="${isOpen}"><span class="sa-chip sa-chip--grey sa-mono">${saEsc(task.task_id || "—")}</span><span class="sa-acc-title" data-task-title="${index}">${saEsc(task.task_name || "") || "Untitled task"}<em>${saEsc(String(task.duration_minutes ?? "—"))} min</em></span>${SA_SVG.chevron}</button>
        ${isOpen ? `<div class="sa-acc-body"><div class="sa-grid">
          <div class="sa-field"><label for="sa-task-id">Task ID</label><input class="sa-input sa-mono" id="sa-task-id" data-task-field="task_id" value="${saEsc(task.task_id || "")}" autocomplete="off"></div>
          <div class="sa-field"><label for="sa-task-min">Duration (minutes)</label><input class="sa-input" id="sa-task-min" type="number" min="1" step="1" data-task-field="duration_minutes" value="${saEsc(String(task.duration_minutes ?? ""))}"></div>
          <div class="sa-field sa-wide"><label for="sa-task-name">Task name</label><input class="sa-input" id="sa-task-name" data-task-field="task_name" value="${saEsc(task.task_name || "")}" autocomplete="off"></div>
          <div class="sa-field sa-wide"><label for="sa-task-desc">Description</label><textarea class="sa-input" id="sa-task-desc" rows="3" data-task-field="description">${saEsc(task.description || "")}</textarea></div>
          <div class="sa-field sa-wide"><span class="sa-label">Tools required <span>(press Enter to add)</span></span>${saChipBox("sa-task-tools", Array.isArray(task.tools_required) ? task.tools_required : [], "Add a tool…")}</div>
          ${extra.map(key => `<div class="sa-field"><label for="sa-task-x-${saEsc(key)}">${saEsc(saHuman(key))}</label><input class="sa-input" id="sa-task-x-${saEsc(key)}" data-task-field="${saEsc(key)}" data-type="${typeof task[key]}" value="${saEsc(typeof task[key] === "object" ? JSON.stringify(task[key]) : String(task[key] ?? ""))}" ${typeof task[key] === "object" ? "readonly" : ""}></div>`).join("")}
        </div><div class="sa-acc-foot"><button type="button" class="wp-btn wp-btn--sm sa-btn-danger${confirmDel === index ? " is-confirm" : ""}" data-task-delete="${index}">${confirmDel === index ? "Confirm delete" : "Delete task"}</button></div></div>` : ""}
      </div>`;
    }).join("") : `<div class="sa-empty"><b>No ${saEsc(label.toLowerCase())} tasks for ${saEsc(code)}</b>Use “Add task” to create the first one.</div>`}`;
}
const saTasksDirtyCheck = () => saSetDirty("maintenance", JSON.stringify(SA.tasks.data) !== SA.tasks.original);

const saTasksBody = saById("sa-tasks-body");
saTasksBody.addEventListener("input", event => {
  const field = event.target.dataset.taskField;
  const task = saTaskList(SA.tasks.freq)[SA.tasks.open];
  if (!field || !task) return;
  if (field === "duration_minutes") {
    const minutes = Number(event.target.value);
    const ok = event.target.value.trim() !== "" && Number.isInteger(minutes) && minutes > 0;
    event.target.classList.toggle("is-bad", !ok);
    if (!ok) return;
    task.duration_minutes = minutes;
  } else if (event.target.dataset.type === "number") {
    if (!Number.isFinite(Number(event.target.value))) return;
    task[field] = Number(event.target.value);
  } else {
    task[field] = event.target.value;
  }
  event.target.classList.remove("is-bad");
  const title = saTasksBody.querySelector(`[data-task-title="${SA.tasks.open}"]`);
  if (title) {
    title.firstChild.textContent = task.task_name || "Untitled task";
    title.querySelector("em").textContent = `${task.duration_minutes ?? "—"} min`;
  }
  saTasksDirtyCheck();
});
saTasksBody.addEventListener("sa-chips", event => {
  const task = saTaskList(SA.tasks.freq)[SA.tasks.open];
  if (!task) return;
  task.tools_required = saChipValuesOf(event.target.closest("[data-chipbox]"));
  saTasksDirtyCheck();
});
saTasksBody.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button) return;
  const data = button.dataset;
  if (data.freq) {
    SA.tasks.freq = data.freq;
    SA.tasks.open = null;
    SA.tasks.confirmDel = null;
    renderSuperadminTasks();
    saTasksBody.querySelector(`[data-freq="${data.freq}"]`)?.focus();
  } else if (data.taskToggle !== undefined) {
    const index = Number(data.taskToggle);
    SA.tasks.open = SA.tasks.open === index ? null : index;
    SA.tasks.confirmDel = null;
    renderSuperadminTasks();
    saTasksBody.querySelector(`[data-task-toggle="${index}"]`)?.focus();
  } else if (data.taskDelete !== undefined) {
    const index = Number(data.taskDelete);
    if (SA.tasks.confirmDel !== index) {
      SA.tasks.confirmDel = index;
      renderSuperadminTasks();
      saTasksBody.querySelector(`[data-task-delete="${index}"]`)?.focus();
      return;
    }
    saTaskList(SA.tasks.freq).splice(index, 1);
    SA.tasks.open = null;
    SA.tasks.confirmDel = null;
    saTasksDirtyCheck();
    renderSuperadminTasks();
  } else if (data.taskAdd !== undefined) {
    const freq = SA.tasks.freq;
    if (!Array.isArray(SA.tasks.data[freq])) SA.tasks.data[freq] = [];
    const list = SA.tasks.data[freq];
    const next = saNextId(list, "task_id") || `${freq.replace(/_/g, "").toUpperCase()}-${String(list.length + 1).padStart(3, "0")}`;
    list.push({ task_id: next, task_name: "", description: "", tools_required: [], duration_minutes: 15 });
    SA.tasks.open = list.length - 1;
    SA.tasks.confirmDel = null;
    saTasksDirtyCheck();
    renderSuperadminTasks();
    saById("sa-task-name")?.focus();
  }
});
saById("superadmin-maintenance-select").addEventListener("change", async event => {
  const code = event.target.value;
  if (SA.dirty.maintenance) {
    event.target.value = SA.tasks.code;
    const discard = await saConfirm({ eyebrow: "Maintenance", title: "Discard unsaved changes?", text: `Your changes to the ${SA.tasks.code} tasks have not been saved.`, confirm: "Discard changes", cancel: "Keep editing", danger: true });
    if (!discard) return;
    saSetDirty("maintenance", false);
  }
  loadSuperadminMaintenance(code);
});
saById("superadmin-maintenance-save-btn").addEventListener("click", async () => {
  if (!SA.tasks.data) return;
  // Every task needs a name and a positive whole number of minutes.
  for (const [freq, name] of SA_FREQ) {
    const index = saTaskList(freq).findIndex(task => !String(task.task_name || "").trim() || !(Number.isInteger(task.duration_minutes) && task.duration_minutes > 0));
    if (index >= 0) {
      SA.tasks.freq = freq;
      SA.tasks.open = index;
      renderSuperadminTasks();
      const task = saTaskList(freq)[index];
      const field = !String(task.task_name || "").trim() ? "sa-task-name" : "sa-task-min";
      saById(field)?.classList.add("is-bad");
      saById(field)?.focus();
      saMessage("superadmin-maintenance-message", `${name} task ${task.task_id || index + 1} needs a name and a duration of at least 1 minute.`, "error");
      return;
    }
  }
  const button = saById("superadmin-maintenance-save-btn");
  button.disabled = true;
  button.textContent = "Saving…";
  try {
    await saApi("/superadmin/maintenance/" + encodeURIComponent(SA.tasks.code), { method: "PUT", json: { maintenance_tasks: SA.tasks.data } });
    SA.tasks.original = JSON.stringify(SA.tasks.data);
    saSetDirty("maintenance", false);
    saMessage("superadmin-maintenance-message");
    showPageToast(`Tasks saved for ${SA.tasks.code}`);
  } catch (err) {
    saMessage("superadmin-maintenance-message", err.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = "Save tasks";
  }
});

// ==================== Branding ====================
const SA_LOGO_TYPES = /\.(png|jpe?g|svg|webp)$/i;
async function loadSuperadminBranding() {
  try {
    const res = await fetch(API_BASE + "/site-settings/branding", { cache: "no-store" });
    const data = await res.json();
    SA.branding.path = data.logo_path || "/static/branding/NavikaLogo.png";
  } catch (_) {
    SA.branding.path = SA.branding.path || "/static/branding/NavikaLogo.png";
  }
  renderSuperadminBranding();
}
function renderSuperadminBranding() {
  const custom = /\/CustomLogo\./i.test(SA.branding.path);
  if (!SA.branding.file) saById("superadmin-logo-preview").src = SA.branding.path;
  saById("superadmin-logo-preview").alt = SA.branding.file ? "Preview of the new logo" : "Current NAVIKA logo";
  saById("sa-brand-eyebrow").textContent = SA.branding.file ? "Preview" : "Current site identity";
  saById("sa-brand-state").textContent = SA.branding.file ? `${SA.branding.file.name} is ready to upload.` : custom ? "Custom logo in use." : "The NAVIKA default is in use.";
  saById("sa-logo-name").textContent = SA.branding.file ? SA.branding.file.name : "Drop a new logo here or choose a file";
  saById("superadmin-logo-upload-btn").disabled = !SA.branding.file;
  const reset = saById("superadmin-logo-reset-btn");
  reset.disabled = !custom;
  reset.classList.toggle("sa-btn-danger", SA.branding.confirmReset);
  reset.classList.toggle("is-confirm", SA.branding.confirmReset);
  reset.textContent = SA.branding.confirmReset ? "Confirm restore" : "Restore NAVIKA default";
}
function saChooseLogo(file) {
  if (!file) return;
  if (!SA_LOGO_TYPES.test(file.name) && !/^image\/(png|jpeg|svg\+xml|webp)$/.test(file.type)) {
    saMessage("superadmin-branding-message", "Use a PNG, JPG, SVG or WebP file.", "error");
    return;
  }
  if (file.size > 2 * 1024 * 1024) {
    saMessage("superadmin-branding-message", "The file is larger than 2 MB.", "error");
    return;
  }
  if (SA.branding.previewUrl) URL.revokeObjectURL(SA.branding.previewUrl);
  SA.branding.file = file;
  SA.branding.previewUrl = URL.createObjectURL(file);
  saById("superadmin-logo-preview").src = SA.branding.previewUrl;
  saMessage("superadmin-branding-message");
  renderSuperadminBranding();
}
saById("superadmin-logo-file").addEventListener("change", event => { saChooseLogo(event.target.files[0]); event.target.value = ""; });
const saLogoDrop = saById("sa-logo-drop");
["dragenter", "dragover"].forEach(type => saLogoDrop.addEventListener(type, event => { event.preventDefault(); saLogoDrop.classList.add("is-over"); }));
["dragleave", "drop"].forEach(type => saLogoDrop.addEventListener(type, event => { event.preventDefault(); saLogoDrop.classList.remove("is-over"); }));
saLogoDrop.addEventListener("drop", event => saChooseLogo(event.dataTransfer?.files?.[0]));
saById("superadmin-logo-upload-btn").addEventListener("click", async () => {
  const file = SA.branding.file;
  if (!file) return;
  const button = saById("superadmin-logo-upload-btn");
  button.disabled = true;
  saMessage("superadmin-branding-message", "Uploading…");
  const form = new FormData();
  form.append("logo_file", file);
  try {
    const data = await saApi("/superadmin/branding/logo", { method: "POST", body: form });
    SA.branding.file = null;
    if (SA.branding.previewUrl) URL.revokeObjectURL(SA.branding.previewUrl);
    SA.branding.previewUrl = null;
    SA.branding.path = data.logo_path;
    applySiteBranding({ logo_path: data.logo_path });
    saMessage("superadmin-branding-message");
    renderSuperadminBranding();
    showPageToast("Logo updated across the app");
  } catch (err) {
    saMessage("superadmin-branding-message", err.message, "error");
    button.disabled = false;
  }
});
saById("superadmin-logo-reset-btn").addEventListener("click", async () => {
  if (!SA.branding.confirmReset) {
    // First press asks; the second press removes the custom logo.
    SA.branding.confirmReset = true;
    renderSuperadminBranding();
    saMessage("superadmin-branding-message", "The custom logo file will be removed and the NAVIKA default shown everywhere.", "error");
    return;
  }
  const button = saById("superadmin-logo-reset-btn");
  button.disabled = true;
  try {
    const data = await saApi("/superadmin/branding/reset", { method: "POST" });
    SA.branding.path = data.logo_path;
    SA.branding.confirmReset = false;
    applySiteBranding({ logo_path: data.logo_path });
    saMessage("superadmin-branding-message");
    renderSuperadminBranding();
    showPageToast("NAVIKA default logo restored");
  } catch (err) {
    SA.branding.confirmReset = false;
    renderSuperadminBranding();
    saMessage("superadmin-branding-message", err.message, "error");
  }
});
saById("superadmin-logo-reset-btn").addEventListener("blur", () => {
  setTimeout(() => {
    if (SA.branding.confirmReset && document.activeElement !== saById("superadmin-logo-reset-btn")) {
      SA.branding.confirmReset = false;
      saMessage("superadmin-branding-message");
      renderSuperadminBranding();
    }
  }, 150);
});

// ==================== Audit log ====================
const SA_ACTIONS = {
  "superadmin.login": "Signed in", "settings.update": "Updated settings", "users.add": "Created account",
  "users.update": "Updated account", "superadmin.user_update": "Updated account", "users.delete": "Removed account",
  "users.permissions_update": "Changed account permissions", "branding.logo_update": "Uploaded site logo",
  "branding.logo_reset": "Restored site logo", "fault.upsert": "Saved fault answer", "fault.delete": "Removed fault answer",
  "faults.reingest": "Rebuilt fault catalog", "reference.update": "Updated reference content", "maintenance.update": "Updated maintenance tasks",
  "spare.quantity.update": "Updated spare quantity", "spares.stock.adjust": "Adjusted spare stock",
};
const saAuditAction = action => SA_ACTIONS[action] || saHuman(String(action || "System action").replace(/\./g, " "));
function saAuditDetails(entry) {
  const readable = value => {
    if (Array.isArray(value)) return value.length ? value.map(readable).join(", ") : "none";
    if (saIsObject(value)) return Object.entries(value).map(([key, inner]) => `${saHuman(key)}: ${readable(inner)}`).join("; ");
    if (value === true) return "yes";
    if (value === false) return "no";
    return String(value ?? "—");
  };
  const details = saIsObject(entry.details) ? entry.details : {};
  const parts = Object.entries(details).map(([key, value]) => `${saHuman(key)}: ${readable(value)}`);
  return parts.length ? parts.join(" · ") : "No extra details";
}
async function loadSuperadminAudit(notify = false) {
  try {
    const data = await saApi("/superadmin/audit-log");
    SA.audit = data.entries || [];
    const select = saById("sa-audit-actor");
    const current = select.value;
    const actors = [...new Set(SA.audit.map(entry => entry.actor || "system"))].sort();
    select.innerHTML = '<option value="">All actors</option>' + actors.map(actor => `<option ${actor === current ? "selected" : ""}>${saEsc(actor)}</option>`).join("");
    renderSuperadminAudit();
    if (notify) showPageToast("Audit log is up to date");
  } catch (err) {
    saById("superadmin-audit-list").innerHTML = `<div class="sa-empty"><b>The audit log could not be loaded</b>${saEsc(err.message)}</div>`;
  }
}
function renderSuperadminAudit() {
  const query = saById("sa-audit-search").value.trim().toLowerCase();
  const actor = saById("sa-audit-actor").value;
  const list = SA.audit.filter(entry => (!actor || (entry.actor || "system") === actor)
    && (!query || `${saAuditAction(entry.action)} ${entry.action} ${entry.target ?? ""} ${saAuditDetails(entry)}`.toLowerCase().includes(query)));
  saById("sa-audit-count").textContent = `${list.length} of ${saPlural(SA.audit.length, "entry", "entries")}`;
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  saById("superadmin-audit-list").innerHTML = list.length ? `<div class="sa-table-wrap"><table class="sa-table">
    <thead><tr><th>Time (UTC)</th><th>Actor</th><th>Action</th><th>Target</th><th>What changed</th></tr></thead>
    <tbody>${list.map(entry => {
      const time = new Date(entry.ts || "");
      const valid = !Number.isNaN(time.getTime());
      const day = valid ? `${time.getUTCDate()} ${months[time.getUTCMonth()]} ${time.getUTCFullYear()}` : saEsc(entry.ts || "—");
      const clock = valid ? time.toISOString().slice(11, 19) : "";
      const who = entry.actor || "system";
      return `<tr>
        <td style="white-space:nowrap"><time datetime="${saEsc(entry.ts || "")}"><b>${day}</b><span class="sa-sub">${clock}</span></time></td>
        <td><span class="sa-chip${who === "superadmin" ? "" : " sa-chip--grey"}">${saEsc(who)}</span></td>
        <td><b>${saEsc(saAuditAction(entry.action))}</b><span class="sa-sub sa-mono">${saEsc(entry.action || "")}</span></td>
        <td class="sa-mono sa-wrap">${saEsc(entry.target ?? "—")}</td>
        <td class="sa-wrap sa-wrap--wide">${saEsc(saAuditDetails(entry))}</td>
      </tr>`;
    }).join("")}</tbody></table></div>`
    : `<div class="sa-empty"><b>${SA.audit.length ? "No entries match" : "No actions recorded yet"}</b>${SA.audit.length ? "Clear the search or choose All actors." : ""}</div>`;
}
saById("sa-audit-search").addEventListener("input", renderSuperadminAudit);
saById("sa-audit-actor").addEventListener("change", renderSuperadminAudit);
saById("superadmin-audit-refresh-btn").addEventListener("click", () => loadSuperadminAudit(true));


sidebarButtons.forEach(button => {
  button.addEventListener("click", () => {
    if (button === technicalLibraryToggle) return;
    const target = button.dataset.screen;
    if (target === "app") showScreen("app");
    else if (target === "hub") showHub();
    else if (target === "logbook") { showScreen("logbook"); openLogbook(); }
    else if (target === "maintenance") openMaintenancePage();
    else if (target === "defect-history") { showScreen("logbook"); openLogbook(); setLogbookView("history"); }
    else if (target === "spares") { showScreen("spares"); openSpares(); }
    else if (target === "documents") { showScreen("documents"); openDocuments(); }
    else if (target === "reference") { showScreen("reference"); openReference(); }
    else if (target === "subsystem") { showScreen("subsystem"); openSubsystemWalkthrough(); }
    else if (target === "screen-cast") showScreen("screen-cast");
    else if (target === "admin" && (isAdministrator(currentUser?.role) || currentUser?.role === "superadmin")) {
      openAdminPanel();
    }
    else if (target === "superadmin" && ["superadmin", "ship_superadmin"].includes(currentUser?.role)) {
      showScreen("superadmin");
      initSuperadminConsole();
    }
  });
});

technicalLibraryToggle?.addEventListener("click", () => {
  const isAlreadyOpen = technicalLibraryFolder?.classList.contains("is-open");
  setTechnicalLibraryFolder(!isAlreadyOpen);
});

technicalLibraryNavButtons.forEach(button => {
  button.addEventListener("click", () => {
    setTechnicalLibraryFolder(true);
    openLibrarySection(button.dataset.libraryScreen);
  });
});

// ==================== LOGBOOK ====================

// A record has more real-world states than "open"/"resolved": a technician
// can report a fix through the chat assistant (work_status starts with
// "Resolution reported") well before an admin records the actual work,
// parts and verification that closes it (completed_on). Badges that only
// checked completed_on showed every one of those as "Open", which reads as
// if the resolution report never registered. This is the one place that
// turns an entry into a user-facing status label + CSS tone, so every
// status badge in the app stays in sync.
function describeRecordStatus(entry) {
  if (entry.completed_on) return { label: "Completed", tone: "completed" };
  const workStatus = String(entry.work_status || "").trim();
  // The Logbook edit form's own "Record status: Completed" is what a
  // technician actually picks to close a record out; completed_on is
  // normally stamped automatically alongside it (see the save handler), but
  // this keeps the badge honest even for an entry saved before that existed.
  if (/^completed/i.test(workStatus)) return { label: "Completed", tone: "completed" };
  if (/^resolution reported/i.test(workStatus)) return { label: "Resolution Reported", tone: "reported" };
  if (/^draft/i.test(workStatus)) return { label: "Draft — Needs Confirmation", tone: "draft" };
  return { label: "Needs Action", tone: "open" };
}

function formatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso + "T00:00:00");
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

function operationalRecordRemarks(entry) {
  return String(entry.remarks || "").replace(/Auto-logged from assistant query\.?\s*/gi, "")
    .replace(/NAVIKA guidance is pending technician confirmation\.?/gi, "Awaiting technician work details and verification.");
}

function formatLogbookTimestamp(value) {
  if (!value) return "Not recorded";
  const timestamp = new Date(value);
  if (isNaN(timestamp.getTime())) return value;
  return timestamp.toLocaleString("en-GB", {
    day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

function syncLogbookView() {
  const isHistory = logbookView === "history";
  const isMaintenance = logbookView === "maintenance";
  const isAdmin = ["admin", "superadmin"].includes(currentUser?.role);
  logbookViewButtons.forEach(button => {
    const active = button.dataset.logbookView === logbookView;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  logbookSearch.placeholder = isMaintenance ? "Search maintenance, person or parts used" : isHistory ? "Search defect, cause, action or parts used" : "Search maintenance or defect records";
  // The Maintenance tab lists every maintenance record: open drafts and completed work.
  logbookStatusFilter.innerHTML = isMaintenance
    ? '<option value="all">All status</option><option value="open">Still open</option><option value="resolved">Completed</option><option value="spares">Maintenance with parts used</option>'
    : isHistory
      ? '<option value="all">All status</option><option value="open">Still open</option><option value="resolved">Completed</option><option value="spares">Defects with parts used</option>'
      : '<option value="all">All status</option><option value="open">Still open</option><option value="resolved">Completed</option>';
  logbookStatusFilter.value = logbookStatus;
  logbookTableHead.innerHTML = isHistory
    ? '<tr><th>Ref</th><th>Reported</th><th>Defect &amp; cause</th><th>Action taken</th><th>Parts used</th><th>Status</th><th><span class="sr-only">Actions</span></th></tr>'
    : '<tr><th>Type</th><th>Ref</th><th>Date</th><th>Record</th><th>By</th><th>Status</th><th><span class="sr-only">Actions</span></th></tr>';
  logbookNewEntryBtn.hidden = !(!isHistory && hasPermission("logbook.write"));
  // Bulk import stays administrator-only; it now opens as a pop-up from the
  // header, so it is offered on every view.
  if (logbookImportOpenBtn) logbookImportOpenBtn.hidden = !isAdmin;
  if (!isAdmin) setLogbookImportOpen(false);
  logbookPrevMonth.disabled = false;
  logbookNextMonth.disabled = false;
  logbookSummaryDetailsBtn.style.display = "inline-flex";
}

function setLogbookView(view, status = "all") {
  logbookView = ["all", "maintenance", "history"].includes(view) ? view : "all";
  logbookStatus = status;
  logbookPage = 1;
  syncLogbookView();
  logbookRenderSignature = "";
  loadLogbook({ forceRender: true });
}

function openLogbook() {
  closeLogbookDetail();
  if (logbookMonth === null) {
    const today = new Date();
    logbookMonth = today.getMonth() + 1;
    logbookYear = today.getFullYear();
  }
  logbookMessage.textContent = "";
  cancelLogbookForm();
  logbookPage = 1;
  syncLogbookView();
  loadLogbook({ forceRender: true });
  startLogbookAutoRefresh();
}

function startLogbookAutoRefresh() {
  stopLogbookAutoRefresh();
  logbookPollTimer = setInterval(() => {
    if (logbookScreen.style.display === "flex") {
      loadLogbook({ silent: true });
    }
  }, LOGBOOK_POLL_INTERVAL_MS);
}

function stopLogbookAutoRefresh() {
  if (logbookPollTimer) clearInterval(logbookPollTimer);
  logbookPollTimer = null;
}

async function loadLogbook({ silent = false, forceRender = false } = {}) {
  if (logbookLoadInFlight) {
    // A delete can finish while the two-second poll is still reading the old
    // snapshot. Queue one authoritative refresh instead of allowing that
    // stale response to win the race.
    if (forceRender) logbookRefreshQueued = true;
    return;
  }
  logbookLoadInFlight = true;
  const requestMutationVersion = logbookMutationVersion;
  const sessionGeneration = assistantConversationGeneration;
  try {
    const res = await fetch(API_BASE + "/logbook/list", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ month: logbookMonth, year: logbookYear, record_type: logbookView === "history" ? "defect" : logbookView === "maintenance" ? "maintenance" : null }),
    });
    if (handleUnauthorized(res)) return;
    const responseText = await res.text();
    let data;
    try {
      data = JSON.parse(responseText);
    } catch (_) {
      throw new Error(
        res.ok
          ? "Server returned an invalid logbook response"
          : `Server error ${res.status}: ${responseText || res.statusText}`
      );
    }
    if (res.ok && data.success) {
      // A successful response can still be stale when a delete completed
      // while this request was in flight. Ignore it; the queued refresh will
      // render the server's post-mutation snapshot.
      if (requestMutationVersion !== logbookMutationVersion) return;
      if (!logbookEntriesCache.length && sessionGeneration === assistantConversationGeneration && currentUser) {
        logbookEntriesCache = data.entries; updateLogbookTypeCounts(data.entries);
        renderLogbookSummary(data.summary, data.entries); renderLogbookEntries(data.entries);
      }
      const imported = await getImportedPresentation(["logs"]);
      if (requestMutationVersion !== logbookMutationVersion || sessionGeneration !== assistantConversationGeneration || !currentUser) return;
      const references = imported.logs.filter(entry => logbookView === "history" ? entry.record_type === "defect" : logbookView === "maintenance" ? entry.record_type === "maintenance" : true);
      const entries = [...data.entries, ...references];
      const signature = JSON.stringify({ summary: data.summary, entries });
      if (forceRender || signature !== logbookRenderSignature) {
        updateLogbookTypeCounts(data.entries);
        renderLogbookSummary(data.summary, data.entries);
        logbookEntriesCache = entries;
        renderLogbookEntries(entries);
        if (imported.error) logbookMessage.textContent = imported.error;
        logbookRenderSignature = signature;
      }
    } else {
      if (!silent) {
        logbookMessage.className = "auth-message error";
        logbookMessage.textContent = data.message || "Failed to load logbook";
      }
    }
  } catch (err) {
    if (!silent) {
      logbookMessage.className = "auth-message error";
      logbookMessage.textContent = "Connection error: " + err.message;
    }
  } finally {
    logbookLoadInFlight = false;
    if (logbookRefreshQueued) {
      logbookRefreshQueued = false;
      void loadLogbook({ silent: true, forceRender: true });
    }
  }
}

function renderLogbookSummaryLegacy(summary) {
  logbookMonthLabel.textContent = `${MONTH_NAMES[summary.month - 1]} ${summary.year}`;
  const metrics = [
    ["Open from last month", "Already open on the first day", summary.brought_forward, "neutral"],
    ["New problems", "Reported this month", summary.occurred, "new"],
    ["Fixed", "Finished this month", summary.rectified, "resolved"],
    ["Still open", "Needs action", summary.outstanding, "outstanding"],
  ];
  logbookKpis.innerHTML = metrics.map(([label, helper, bucket, tone]) => `
    <article class="logbook-kpi logbook-kpi--${tone}">
      <span>${label}</span><strong>${bucket.count}</strong><small>${helper}</small>
    </article>
  `).join("");
  logbookSummaryCache = summary;
  const openItems = summary.outstanding.count;
  const fixedItems = summary.rectified.count;
  const statusTotal = openItems + fixedItems;
  const fixedRate = statusTotal ? Math.round((fixedItems / statusTotal) * 100) : 0;
  const openAngle = statusTotal ? Math.round((openItems / statusTotal) * 360) : 360;
  logbookMonthlyFlow.innerHTML = `
    <div class="logbook-chart-heading"><div><span class="logbook-eyebrow">WORK STATUS</span><strong>What needs attention now</strong></div><small>Current open work vs work finished this month</small></div>
    <div class="logbook-donut-layout">
      <div class="logbook-donut" role="img" aria-label="${openItems} items still open and ${fixedItems} items fixed this month" style="--open-angle:${openAngle}deg">
        <div><strong>${openItems}</strong><span>open now</span></div>
      </div>
      <div class="logbook-donut-legend">
        <div><i class="logbook-legend-dot logbook-legend-dot--open"></i><span>Still open</span><b>${openItems}</b></div>
        <div><i class="logbook-legend-dot logbook-legend-dot--fixed"></i><span>Fixed this month</span><b>${fixedItems}</b></div>
        <p>${fixedRate}% of this month's tracked work is complete. <strong>${summary.occurred.count} new problems</strong> were reported.</p>
      </div>
    </div>
  `;
  return;
  const rows = [
    ["No. of defects brought forward from previous month", summary.brought_forward],
    ["No. of defects occurred during the current month", summary.occurred],
    ["No. of defects rectified during the current month", summary.rectified],
    ["No. of defects outstanding", summary.outstanding],
  ];
  logbookSummaryBody.innerHTML = rows.map(([label, bucket]) => `
    <tr>
      <td>${escapeHtml(label)}</td>
      <td>${bucket.count}</td>
      <td>${bucket.sl_nos.length ? escapeHtml(bucket.sl_nos.join(", ")) : "—"}</td>
    </tr>
  `).join("");
}

function updateLogbookTypeCounts(entries) {
  const maintenance = entries.filter(entry => entry.record_type === "maintenance");
  if (logbookView !== "history") {
    logbookTypeCounts.maintenance = maintenance.length;
    logbookTypeCounts.maintenanceCompleted = maintenance.filter(entry => entry.completed_on).length;
  }
  if (logbookView !== "maintenance") {
    logbookTypeCounts.defect = entries.filter(entry => entry.record_type === "defect").length;
  }
  // Tab counts match the rows each tab lists before search or status filters.
  const tabCounts = {
    all: logbookTypeCounts.maintenance + logbookTypeCounts.defect,
    maintenance: logbookTypeCounts.maintenance,
    defect: logbookTypeCounts.defect,
  };
  logbookViewCounts.forEach(count => { count.textContent = tabCounts[count.dataset.logbookCount]; });
}

const LOGBOOK_KPI_TONES = { maintenance: "blue", defect: "purple", resolved: "green", open: "orange" };
const LOGBOOK_STATUS_TONES = { completed: "green", open: "orange", reported: "blue", draft: "grey" };
const LOGBOOK_KPI_ICONS = {
  maintenance: '<path d="M14.5 6.5a4 4 0 0 0 5 5L21 13l-8 8a2.1 2.1 0 0 1-3-3l8-8zM14.5 6.5 16 5l3 3"/>',
  defect: '<path d="M12 3 2.5 20h19z"/><path d="M12 10v4M12 17h.01"/>',
  resolved: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  open: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
};

function renderLogbookSummary(summary, entries = []) {
  logbookMonthLabel.textContent = `${MONTH_NAMES[summary.month - 1]} ${summary.year}`;
  logbookSummaryCache = summary;
  const openItems = summary.outstanding.count;
  const fixedItems = summary.rectified.count;
  const partsUsed = entries.filter(entry => String(entry.spares_used || "").trim()).length;
  const defectCounts = entries.reduce((counts, entry) => {
    const key = String(entry.defect || "Unnamed defect").trim().toLowerCase();
    counts[key] = (counts[key] || 0) + 1;
    return counts;
  }, {});
  const repeatRecords = Object.values(defectCounts).reduce((total, count) => total + (count > 1 ? count : 0), 0);
  const maintenanceRows = entries.filter(entry => entry.record_type === "maintenance").length;
  const defectRows = entries.filter(entry => entry.record_type === "defect").length;
  const metrics = [
    ["Maintenance records", "Technician-entered work", logbookTypeCounts.maintenance, "maintenance"],
    ["Defect records", "Reported equipment faults", logbookTypeCounts.defect, "defect"],
    ["Fixed", "Completed repairs", fixedItems, "resolved"],
    ["Still open", "Needs action", openItems, "open"],
  ];
  logbookKpis.innerHTML = metrics.map(([label, helper, count, filter]) => `
    <button type="button" class="wp-kpi wp-kpi--${LOGBOOK_KPI_TONES[filter]}" data-logbook-kpi="${filter}" aria-label="${escapeHtml(`${label}: ${count}. Show these records`)}">
      <span class="wp-kpi-icon" aria-hidden="true"><svg viewBox="0 0 24 24">${LOGBOOK_KPI_ICONS[filter]}</svg></span>
      <span><b>${count}</b><small>${label}</small><em>${helper}</em></span>
    </button>`).join("");
  const statusSlices = [["Still open", openItems, "#e07b12"], ["Fixed", fixedItems, "#15935f"]];
  // Maintenance tab: open drafts against completed work, for the records shown.
  const maintenanceCompletedRows = entries.filter(entry => entry.completed_on).length;
  const maintenanceStatusSlices = [["Still open", Math.max(0, entries.length - maintenanceCompletedRows), "#e07b12"], ["Completed", maintenanceCompletedRows, "#15935f"]];
  const sourceSlices = logbookView === "maintenance"
    ? [["Parts recorded", partsUsed, "#2a9d8f"], ["No parts recorded", Math.max(0, entries.length - partsUsed), "#7a5bd0"]]
    : logbookView === "history"
    ? [["First-time fault records", Math.max(0, entries.length - repeatRecords), "#0f62d8"], ["Repeat fault records", repeatRecords, "#7a5bd0"]]
    : [["Maintenance", maintenanceRows, "#0f62d8"], ["Defects", defectRows, "#7a5bd0"]];
  const statusTitle = logbookView === "maintenance" ? "Maintenance status" : "What needs attention";
  const statusCaption = logbookView === "maintenance" ? "Open maintenance drafts compared with completed maintenance." : "Open work compared with repairs completed this month.";
  logbookMonthlyFlow.innerHTML = makeLogbookPie(statusTitle, logbookView === "maintenance" ? maintenanceStatusSlices : statusSlices, statusCaption)
    + makeLogbookPie(logbookView === "maintenance" ? "Parts recorded for maintenance" : logbookView === "history" ? "Defect history details" : "What is in this logbook", sourceSlices, "A simple breakdown of the records shown in this view.");
}

function makeLogbookPie(title, slices, caption) {
  const cleanSlices = slices.map(([label, value, color]) => [label, Math.max(0, Number(value) || 0), color]);
  const total = cleanSlices.reduce((sum, [, value]) => sum + value, 0);
  let progress = 0;
  const gradient = (total ? cleanSlices : [["No records", 1, "var(--chart-empty, #dbe8f5)"]]).map(([, value, color]) => {
    const start = progress;
    progress += total ? (value / total) * 360 : 360;
    return `${color} ${start}deg ${progress}deg`;
  }).join(", ");
  return `<section class="wp-card lb-mini"><h3>${escapeHtml(title)}</h3><p>${escapeHtml(caption)}</p><div class="lb-donut-row"><div class="logbook-pie lb-donut" role="img" aria-label="${escapeHtml(cleanSlices.map(([label, value]) => `${label}: ${value}`).join(", "))}" style="--pie-gradient:conic-gradient(${gradient})"><strong>${total}</strong></div><div class="lb-legend">${cleanSlices.map(([label, value, color]) => `<div><i style="background:${color}"></i><span>${escapeHtml(label)}</span><b>${value}</b></div>`).join("")}</div></div></section>`;
}

logbookKpis.addEventListener("click", event => {
  const card = event.target.closest("[data-logbook-kpi]");
  if (!card) return;
  const filter = card.dataset.logbookKpi;
  if (filter === "maintenance") setLogbookView("maintenance");
  else if (filter === "defect") setLogbookView("history");
  else {
    logbookStatus = filter;
    logbookStatusFilter.value = filter;
    logbookPage = 1;
    renderLogbookEntries(logbookEntriesCache);
  }
});

// One short confirmation message shared by the work pages (Logbook,
// Maintenance). It lives on <body> so it stays visible across screens.
const pageToast = document.getElementById("page-toast");
function showPageToast(text) {
  if (!pageToast || !text) return;
  pageToast.textContent = text;
  pageToast.classList.add("show");
  clearTimeout(showPageToast.timer);
  showPageToast.timer = setTimeout(() => pageToast.classList.remove("show"), 2600);
}

function getFilteredLogbookEntries(entries) {
  const query = (logbookSearch.value || "").trim().toLowerCase();
  return entries.filter(entry => {
    const isResolved = Boolean(entry.completed_on);
    if (logbookView === "maintenance" && entry.record_type !== "maintenance") return false;
    if (logbookStatus === "maintenance" && entry.record_type !== "maintenance") return false;
    if (logbookStatus === "defect" && entry.record_type !== "defect") return false;
    if (logbookStatus === "open" && isResolved) return false;
    if (logbookStatus === "resolved" && !isResolved) return false;
    if (logbookStatus === "spares" && !String(entry.spares_used || "").trim()) return false;
    if (!query) return true;
    return [
      entry.ser, entry.date_occurred, entry.defect, entry.cause, entry.action_taken,
      entry.undertaken_by, entry.dart_no, entry.spares_used, entry.remarks, entry.provenance?.source_name,
    ].some(value => String(value || "").toLowerCase().includes(query));
  });
}

function logbookStatusChip(entry) {
  const status = describeRecordStatus(entry);
  // The Logbook table names open work "Still open", matching its summary card.
  const label = status.tone === "open" ? "Still open" : status.label;
  return `<span class="wp-chip wp-chip--${LOGBOOK_STATUS_TONES[status.tone] || "orange"}">${label}</span>`;
}

function logbookRowActions(entry, canWrite, noun) {
  if (entry.imported) return `<td class="lb-row-actions"><button type="button" class="wp-ib wp-ib--text" data-import-record="${escapeHtml(entry.id)}">View reference</button></td>`;
  const ser = escapeHtml(entry.ser);
  return `<td class="lb-row-actions"><button type="button" class="view wp-ib wp-ib--text" data-ser="${ser}" aria-label="View ${noun} ${ser}">View</button>${canWrite ? `
    <button type="button" class="edit wp-ib" data-ser="${ser}" aria-label="Edit ${noun} ${ser}" title="Edit">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4l11-11-4-4L4 16v4Z"/><path d="m13.5 6.5 4 4"/></svg>
    </button>
    <button type="button" class="remove wp-ib wp-ib--danger" data-ser="${ser}" aria-label="Delete ${noun} ${ser}" title="Delete">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5"/></svg>
    </button>` : ""}</td>`;
}

function logbookReferenceCell(entry, showDart) {
  return `<td class="lb-ref"><div class="lb-ref-content"><span class="lb-ref-id">#${escapeHtml(entry.ser)}</span>${libraryBadge(entry)}${showDart && entry.dart_no ? `<small>${escapeHtml(entry.dart_no)}</small>` : ""}${entry.source === "historical_import" ? '<small class="lb-historical">Historical</small>' : ""}</div></td>`;
}

function renderLogbookEntries(entries) {
  const isAdmin = hasPermission("logbook.write");
  const sortedEntries = getFilteredLogbookEntries(filterLibrarySource("Logs", entries, logbookResultsSummary.id, () => renderLogbookEntries(logbookEntriesCache), "local")).sort((a, b) => {
    const dateDifference = Date.parse(b.date_occurred || "") - Date.parse(a.date_occurred || "");
    if (Number.isFinite(dateDifference) && dateDifference !== 0) return dateDifference;
    return String(b.ser || "").localeCompare(String(a.ser || ""), undefined, { numeric: true });
  });
  const totalEntries = typeof indexedPages !== "undefined" && indexedPages.logs.data ? indexedPages.logs.data.total : entries.length;
  const resultNoun = logbookView === "history" ? "defect record" : "record";
  const importedCount = entries.filter(entry => entry.imported).length;
  logbookResultsSummary.textContent = sortedEntries.length === totalEntries
    ? `${totalEntries} ${totalEntries === 1 ? resultNoun : `${resultNoun}s`} in this logbook.`
    : `${sortedEntries.length} of ${totalEntries} ${resultNoun}s match your filters.`;
  if (importedCount) logbookResultsSummary.textContent += ` Includes ${importedCount} read-only imported references. Summary cards show local activity.`;
  const pageCount = Math.max(1, Math.ceil((typeof indexedPages !== "undefined" && indexedPages.logs.data ? indexedPages.logs.data.total : sortedEntries.length) / LOGBOOK_PAGE_SIZE));
  logbookPage = Math.min(Math.max(1, logbookPage), pageCount);
  const pageEntries = typeof indexedPages !== "undefined" && indexedPages.logs.drawing ? sortedEntries : sortedEntries.slice((logbookPage - 1) * LOGBOOK_PAGE_SIZE, logbookPage * LOGBOOK_PAGE_SIZE);
  logbookPageLabel.textContent = `Page ${logbookPage} of ${pageCount}`;
  logbookPagePrev.disabled = logbookPage === 1;
  logbookPageNext.disabled = logbookPage === pageCount;
  const emptyRow = `<tr class="lb-empty-row"><td colspan="7"><div class="wp-empty"><b>No records found</b>Try a different search or filter.</div></td></tr>`;
  if (logbookView === "history") {
    logbookBody.innerHTML = pageEntries.map(entry => `
      <tr>
        ${logbookReferenceCell(entry, false)}
        <td class="lb-date">${formatDate(entry.date_occurred).replace(" ", " ")}</td>
        <td class="lb-title"><b>${escapeHtml(entry.defect || "Untitled defect")}</b>${entry.cause ? `<span>${escapeHtml(entry.cause)}</span>` : ""}</td>
        <td class="lb-text">${escapeHtml(entry.actual_work || (entry.guidance_source ? "Awaiting work details" : entry.action_taken) || "Not recorded")}</td>
        <td class="lb-text">${escapeHtml(entry.spares_used || "None recorded")}</td>
        <td>${logbookStatusChip(entry)}</td>
        ${logbookRowActions(entry, isAdmin, "defect record")}
      </tr>`).join("") || emptyRow;
  } else {
    logbookBody.innerHTML = pageEntries.map(e => {
      const type = e.record_type === "defect" ? "defect" : "maintenance";
      const person = String(e.undertaken_by || "").trim();
      return `
      <tr>
        <td><span class="wp-chip wp-chip--${type === "defect" ? "purple" : "blue"}">${e.imported && e.record_type === "reference" ? "Reference" : type === "defect" ? "Defect" : "Maintenance"}</span></td>
        ${logbookReferenceCell(e, true)}
        <td class="lb-date">${formatDate(e.date_occurred).replace(" ", " ")}</td>
        <td class="lb-title"><b>${escapeHtml(e.defect || "Untitled record")}</b>${e.cause ? `<span>${escapeHtml(e.cause)}</span>` : ""}</td>
        <td>${person ? `<div class="lb-by"><span class="lb-av" aria-hidden="true">${escapeHtml(person[0])}</span>${escapeHtml(person)}</div>` : '<span class="lb-muted">Not assigned</span>'}</td>
        <td>${logbookStatusChip(e)}${e.completed_on ? `<small class="lb-status-date">${formatDate(e.completed_on)}</small>` : ""}</td>
        ${logbookRowActions(e, isAdmin, "logbook entry")}
      </tr>`;
    }).join("") || emptyRow;
  }
  logbookBody.querySelectorAll("[data-import-record]").forEach(btn => btn.addEventListener("click", () => showImportedLogRecord(btn.dataset.importRecord)));
  logbookBody.querySelectorAll("button.view").forEach(btn => btn.addEventListener("click", () => openLogbookDetail(btn.dataset.ser)));
  if (isAdmin) {
    logbookBody.querySelectorAll("button.edit").forEach(btn => btn.addEventListener("click", () => openLogbookEditForm(btn.dataset.ser)));
    logbookBody.querySelectorAll("button.remove").forEach(btn => btn.addEventListener("click", () => deleteLogbookEntry(btn.dataset.ser)));
  }
}

logbookPagePrev.addEventListener("click", () => {
  if (logbookPage > 1) { logbookPage--; renderLogbookEntries(logbookEntriesCache); }
});
logbookPageNext.addEventListener("click", () => {
  const activeEntries = getFilteredLogbookEntries(logbookEntriesCache);
  const pageCount = Math.max(1, Math.ceil((typeof indexedPages !== "undefined" && indexedPages.logs.data ? indexedPages.logs.data.total : activeEntries.length) / LOGBOOK_PAGE_SIZE));
  if (logbookPage < pageCount) { logbookPage++; renderLogbookEntries(logbookEntriesCache); }
});

logbookSearch.addEventListener("input", () => {
  logbookPage = 1;
  renderLogbookEntries(logbookEntriesCache);
});
logbookStatusFilter.addEventListener("change", () => {
  logbookStatus = logbookStatusFilter.value;
  logbookPage = 1;
  renderLogbookEntries(logbookEntriesCache);
});
logbookViewButtons.forEach(button => button.addEventListener("click", () => setLogbookView(button.dataset.logbookView)));

function logbookVideoLink(video) {
  const value = String(video || "").trim();
  if (!value) return "Not attached";
  if (!/^(https?:\/\/|\/)/i.test(value)) return escapeHtml(value);
  return `<a href="${escapeHtml(value)}" target="_blank" rel="noopener">Open attached video</a>`;
}

function openLogbookDetail(ser) {
  const entry = logbookEntriesCache.find(item => !item.imported && item.ser === ser);
  if (!entry) return;
  const status = entry.work_status || (entry.completed_on ? "Completed" : "Open - needs action");
  const badgeStatus = describeRecordStatus(entry);
  const badgeStatusClass = badgeStatus.tone === "completed" ? "resolved" : badgeStatus.tone;
  const isAiGuidanceRecord = Boolean(entry.guidance_source || entry.ai_question || /auto-logged from assistant/i.test(entry.remarks || ""));
  logbookDetailTitle.textContent = `Record #${entry.ser} - ${status}`;
  const parts = Array.isArray(entry.parts) ? entry.parts : [];
  const assetFields = [
    ["Machine / asset", entry.asset_name],
    ["Machine code", entry.asset_id],
    ["Serial number", entry.asset_serial],
    ["Location", entry.asset_location],
    ["Reported by", entry.reported_by],
    ["Worked by", entry.undertaken_by],
    ["DART / ticket", entry.dart_no],
    ["Completed date", entry.completed_on ? formatDate(entry.completed_on) : ""],
  ].filter(([, value]) => Boolean(value));
  const summaryFields = [
    ["Reported", formatDate(entry.date_occurred)],
    ["Issue / task", entry.defect],
    ["Diagnosis found", entry.diagnosis || entry.cause],
    ["Actual work completed", entry.actual_work],
    ["Planned / reference procedure", entry.guidance_source ? "" : entry.action_taken],
    ["Guidance source", entry.guidance_source],
    ["Notes / handover", operationalRecordRemarks(entry)],
  ].filter(([, value]) => Boolean(value));
  const assetContent = assetFields.length ? `<dl>${assetFields.map(([label, value]) => `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`).join("")}</dl>` : `<p class="logbook-detail-empty">Add the machine, location or ticket when the equipment is identified.</p>`;
  const partsContent = parts.length ? `<div class="logbook-parts-detail">${parts.map(part => `<article><strong>${escapeHtml(part.name || part.part_id || "Part")}</strong><span>${escapeHtml([part.part_id ? `Part ID ${part.part_id}` : "", part.quantity ? `Qty ${part.quantity}` : "", part.action || "Used", part.source || ""].filter(Boolean).join(" · "))}</span>${part.old_part_condition ? `<small>Removed part: ${escapeHtml(part.old_part_condition)}</small>` : ""}</article>`).join("")}</div>` : `<p class="logbook-detail-empty">${entry.no_parts_used ? "No parts or consumables were used." : entry.spares_used ? `Previously recorded parts: ${escapeHtml(entry.spares_used)}` : "Parts used will appear here after the technician records them."}</p>`;
  const recommendations = Array.isArray(entry.recommended_parts) ? entry.recommended_parts : [];
  const recommendationContent = recommendations.length ? `<div class="logbook-parts-detail logbook-parts-detail--recommended">${recommendations.map(part => `<article><strong>${escapeHtml(part.name || part.part_id || "Part")}</strong><span>${escapeHtml([part.part_id ? `Part ID ${part.part_id}` : "", part.recommended_qty ? `Recommended qty ${part.recommended_qty}` : "", part.source || "", part.criticality || ""].filter(Boolean).join(" · "))}</span><small>Recommended by NAVIKA — confirm before use.</small></article>`).join("")}</div>` : `<p class="logbook-detail-empty">NAVIKA did not identify a catalogue part from this procedure.</p>`;
  const closeOutFields = [
    ["Work started", entry.work_started_at ? formatLogbookTimestamp(entry.work_started_at) : ""],
    ["Work finished", entry.work_ended_at ? formatLogbookTimestamp(entry.work_ended_at) : ""],
    ["Test performed", entry.verification_test],
    ["Result", entry.verification_result && entry.verification_result !== "Not verified" ? entry.verification_result : ""],
    ["Verified by", entry.verified_by],
    ["Follow-up date", entry.follow_up_date ? formatDate(entry.follow_up_date) : ""],
  ].filter(([, value]) => Boolean(value));
  const closeOutContent = closeOutFields.length
    ? `<section class="logbook-detail-section"><span>TEST &amp; CLOSE-OUT</span><dl>${closeOutFields.map(([label, value]) => `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`).join("")}</dl></section>`
    : `<section class="logbook-detail-section logbook-detail-section--next"><span>${isAiGuidanceRecord ? "TECHNICIAN CONFIRMATION" : "TEST &amp; CLOSE-OUT"}</span><div class="logbook-detail-next-step"><strong>${isAiGuidanceRecord ? "Complete the work record" : "Close-out details will appear here"}</strong><p>${isAiGuidanceRecord ? "After completing the task, record the actual work, parts used and final test before closing this record." : "Record the work, verification and any follow-up when this task is completed."}</p></div></section>`;
  logbookDetailContent.innerHTML = `
    <div class="logbook-detail-status"><span class="logbook-status logbook-status--${badgeStatusClass}" title="${escapeHtml(status)}">${badgeStatus.label}</span><span>Reference #${escapeHtml(entry.ser)}</span></div>
    <section class="logbook-detail-section"><span>ASSET &amp; OWNERSHIP</span>${assetContent}</section>
    <section class="logbook-detail-section"><span>DIAGNOSIS &amp; WORK</span><dl>${summaryFields.map(([label, value]) => `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`).join("")}</dl></section>
    <section class="logbook-detail-section"><span>PARTS &amp; CONSUMABLES USED</span>${partsContent}</section>
    ${entry.guidance_source ? `<section class="logbook-detail-section"><span>NAVIKA RECOMMENDED PARTS</span>${recommendationContent}</section>` : ""}
    ${closeOutContent}
    <div class="logbook-detail-video"><span>Video evidence</span><strong>${logbookVideoLink(entry.video)}</strong></div>
  `;
  logbookDetailOverlay.hidden = false;
  document.body.classList.add("logbook-detail-open");
  logbookDetailOverlay.querySelector(".logbook-detail-close").focus();
}

function closeLogbookDetail() {
  logbookDetailOverlay.hidden = true;
  document.body.classList.remove("logbook-detail-open");
}

function openLogbookSummaryDetails() {
  if (!logbookSummaryCache) return;
  logbookDetailTitle.textContent = `${MONTH_NAMES[logbookSummaryCache.month - 1]} ${logbookSummaryCache.year} - record numbers`;
  const buckets = [
    ["Open from last month", logbookSummaryCache.brought_forward, "neutral"],
    ["New problems", logbookSummaryCache.occurred, "new"],
    ["Fixed", logbookSummaryCache.rectified, "resolved"],
    ["Still open", logbookSummaryCache.outstanding, "outstanding"],
  ];
  logbookDetailContent.innerHTML = `<div class="logbook-summary-modal-list">${buckets.map(([label, bucket, tone]) => `
    <section class="logbook-summary-modal-row"><div><span class="logbook-serial-dot logbook-serial-dot--${tone}"></span><strong>${label}</strong><small>${bucket.count} ${bucket.count === 1 ? "record" : "records"}</small></div>
      <p>${bucket.sl_nos.length ? escapeHtml(bucket.sl_nos.join(", ")) : "No entries"}</p></section>
  `).join("")}</div>`;
  logbookDetailOverlay.hidden = false;
  document.body.classList.add("logbook-detail-open");
  logbookDetailOverlay.querySelector(".logbook-detail-close").focus();
}

logbookDetailOverlay.querySelectorAll("[data-logbook-detail-close]").forEach(button => {
  button.addEventListener("click", closeLogbookDetail);
});
logbookSummaryDetailsBtn.addEventListener("click", openLogbookSummaryDetails);
document.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  if (logbookImportCard && !logbookImportCard.hidden) setLogbookImportOpen(false);
  else if (!logbookDetailOverlay.hidden) closeLogbookDetail();
  else if (lbAddCard.style.display !== "none") cancelLogbookForm();
});

function clearLogbookForm() {
  Object.values(lbFields).forEach(input => { input.value = ""; });
  logbookParts = [];
  lbNoPartsUsed.checked = false;
  lbFields.work_status.value = "Draft";
  lbFields.verification_result.value = "Not verified";
  lbFields.record_type.value = "maintenance";
  renderLogbookParts();
  clearLogbookFormHighlights();
  setLogbookFormMessage("");
}

function setLogbookFormMessage(text, kind = "error") {
  logbookFormMessage.className = text ? `auth-message ${kind}` : "auth-message";
  logbookFormMessage.textContent = text;
}

function clearLogbookFormHighlights() {
  lbAddCard.querySelectorAll(".field-invalid").forEach(el => el.classList.remove("field-invalid", "field-invalid-shake"));
  lbRecordTabs.forEach(tab => tab.classList.remove("is-invalid"));
}

// ---- The record form is shown in four steps: Details, Work done, Parts,
// Test & close-out. Every field stays in the one form, so saving and
// validation are unchanged; a blocked save jumps to the step that needs work.
const lbRecordTabs = lbAddCard.querySelectorAll("[data-record-step]");
const lbRecordPanes = lbAddCard.querySelectorAll("[data-record-pane]");
const lbRecordBack = document.getElementById("lb-record-back");
const lbRecordNext = document.getElementById("lb-record-next");
const lbRecordNote = document.getElementById("lb-record-note");
const lbAddDraftBtn = document.getElementById("lb-add-draft-btn");
const LB_RECORD_LAST_STEP = lbRecordPanes.length - 1;
let lbRecordStep = 0;

function setLogbookFormStep(step) {
  lbRecordStep = Math.max(0, Math.min(LB_RECORD_LAST_STEP, step));
  lbRecordPanes.forEach(pane => { pane.hidden = Number(pane.dataset.recordPane) !== lbRecordStep; });
  lbRecordTabs.forEach(tab => {
    const active = Number(tab.dataset.recordStep) === lbRecordStep;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-selected", String(active));
    if (active && lbAddCard.style.display === "flex") tab.scrollIntoView({ block: "nearest", inline: "nearest" });
  });
  lbRecordBack.style.visibility = lbRecordStep ? "visible" : "hidden";
  lbRecordNext.hidden = lbRecordStep === LB_RECORD_LAST_STEP;
  lbAddSaveBtn.hidden = lbRecordStep !== LB_RECORD_LAST_STEP;
  lbRecordNote.textContent = `Step ${lbRecordStep + 1} of ${LB_RECORD_LAST_STEP + 1}`;
  lbAddCard.querySelector(".lb-record-body")?.scrollTo({ top: 0 });
}

function openLogbookFormDialog() {
  lbAddCard.style.display = "flex";
  clearLogbookFormHighlights();
  setLogbookFormStep(0);
  // A maintenance completion closes the task, so it cannot be kept as a draft.
  lbAddDraftBtn.hidden = logbookFormMode === "maintenance-completion";
}

// Marks every step that still blocks a Completed record, before the save
// handler stops at the first one.
function flagIncompleteRecordSteps(fields, isClosingWork) {
  const flag = step => lbRecordTabs[step]?.classList.add("is-invalid");
  if (!logbookEditingSer && !fields.defect) flag(0);
  if (!isClosingWork) return;
  if (!fields.actual_work) flag(1);
  if (!fields.parts.length && !fields.no_parts_used) flag(2);
  if (fields.verification_result === "Not verified") flag(3);
}

lbRecordTabs.forEach(tab => tab.addEventListener("click", () => setLogbookFormStep(Number(tab.dataset.recordStep))));
lbRecordBack.addEventListener("click", () => setLogbookFormStep(lbRecordStep - 1));
lbRecordNext.addEventListener("click", () => setLogbookFormStep(lbRecordStep + 1));
// Save as draft keeps the record open for later: a Completed status becomes
// Draft, so the close-out checks are not required yet.
lbAddDraftBtn.addEventListener("click", () => {
  if (/^completed/i.test(lbFields.work_status.value)) lbFields.work_status.value = "Draft";
  lbAddSaveBtn.click();
});

// Flags the exact field that blocked saving — red border plus a brief shake —
// and scrolls/focuses it, rather than leaving the technician to work out
// which of the many fields on this form an error message actually refers to.
// Accepts either a field's own input/select/textarea or a whole section
// (e.g. the parts editor, which has no single input of its own).
function highlightLogbookField(target) {
  if (!target) return;
  const pane = target.closest?.("[data-record-pane]");
  if (pane) {
    setLogbookFormStep(Number(pane.dataset.recordPane));
    lbRecordTabs[Number(pane.dataset.recordPane)]?.classList.add("is-invalid");
  }
  const field = target.closest?.(".field") || target;
  field.classList.remove("field-invalid-shake");
  field.classList.add("field-invalid");
  void field.offsetWidth; // restart the shake animation if this field was already flagged
  field.classList.add("field-invalid-shake");
  field.scrollIntoView({ behavior: "smooth", block: "center" });
  const input = field.matches("input,select,textarea") ? field : field.querySelector("input,select,textarea");
  input?.focus({ preventScroll: true });
  const clear = () => field.classList.remove("field-invalid", "field-invalid-shake");
  input?.addEventListener("input", clear, { once: true });
  input?.addEventListener("change", clear, { once: true });
}

function newLogbookPart(part = {}) {
  return {
    part_id: String(part.part_id || ""),
    name: String(part.name || ""),
    quantity: String(part.quantity || "1"),
    action: String(part.action || "Replaced"),
    source: String(part.source || ""),
    old_part_condition: String(part.old_part_condition || ""),
  };
}

function renderLogbookParts() {
  const locked = lbNoPartsUsed.checked;
  lbAddPartBtn.disabled = locked;
  lbPartsList.innerHTML = logbookParts.map((part, index) => `
    <article class="logbook-part-row" data-part-index="${index}">
      <label>Part ID<input data-part-field="part_id" value="${escapeHtml(part.part_id)}" placeholder="Part number"></label>
      <label>Part name<input data-part-field="name" value="${escapeHtml(part.name)}" placeholder="Part or consumable"></label>
      <label>Qty<input data-part-field="quantity" value="${escapeHtml(part.quantity)}" inputmode="numeric"></label>
      <label>Action<select data-part-field="action"><option${part.action === "Used" ? " selected" : ""}>Used</option><option${part.action === "Replaced" ? " selected" : ""}>Replaced</option><option${part.action === "Removed" ? " selected" : ""}>Removed</option><option${part.action === "Installed" ? " selected" : ""}>Installed</option></select></label>
      <label>Source<input data-part-field="source" value="${escapeHtml(part.source)}" placeholder="Onboard / store"></label>
      <label>Removed part condition<input data-part-field="old_part_condition" value="${escapeHtml(part.old_part_condition)}" placeholder="Failed / worn / reusable"></label>
      <button type="button" class="logbook-remove-part" aria-label="Remove part ${index + 1}">REMOVE</button>
    </article>
  `).join("") || '<p class="logbook-parts-empty">No part lines added. Select “No parts…” or add every item used or replaced.</p>';
  lbPartsList.classList.toggle("is-locked", locked);
}

function collectLogbookParts() {
  return logbookParts.map(newLogbookPart).filter(part => part.part_id || part.name);
}

lbAddPartBtn.addEventListener("click", () => {
  logbookParts.push(newLogbookPart());
  lbNoPartsUsed.checked = false;
  renderLogbookParts();
  lbPartsList.querySelector("input")?.focus();
});
lbNoPartsUsed.addEventListener("change", () => {
  // A completion cannot both consume parts and explicitly state that no parts
  // were used. Clearing the draft keeps the stored record unambiguous.
  if (lbNoPartsUsed.checked) logbookParts = [];
  renderLogbookParts();
});
lbPartsList.addEventListener("input", event => {
  const field = event.target.dataset.partField;
  const index = Number(event.target.closest("[data-part-index]")?.dataset.partIndex);
  if (field && Number.isInteger(index) && logbookParts[index]) logbookParts[index][field] = event.target.value;
});
lbPartsList.addEventListener("change", event => {
  const field = event.target.dataset.partField;
  const index = Number(event.target.closest("[data-part-index]")?.dataset.partIndex);
  if (field && Number.isInteger(index) && logbookParts[index]) logbookParts[index][field] = event.target.value;
});
lbPartsList.addEventListener("click", event => {
  const button = event.target.closest(".logbook-remove-part");
  if (!button) return;
  const index = Number(button.closest("[data-part-index]")?.dataset.partIndex);
  if (Number.isInteger(index)) logbookParts.splice(index, 1);
  renderLogbookParts();
});

// "Draft — Needs Confirmation" (see describeRecordStatus) is driven purely by
// Record status, not by Result — an AI-auto-logged draft still shows that
// badge forever if a technician fills everything in and sets Result to
// Passed but never touches the Record status dropdown, which reads as "I
// updated and saved this, why does it still say Draft". Recording a real
// test result on a draft *is* the technician confirming it, so suggest the
// matching status right there — still just a suggestion, visibly editable
// before Save, never overriding a status the technician already chose.
const LOGBOOK_DRAFT_STATUS_RE = /^draft/i;
const LOGBOOK_RESULT_TO_STATUS = { Passed: "Completed", Failed: "Follow-up required", "Follow-up required": "Follow-up required" };
lbFields.verification_result.addEventListener("change", () => {
  const suggested = LOGBOOK_RESULT_TO_STATUS[lbFields.verification_result.value];
  if (!suggested || !LOGBOOK_DRAFT_STATUS_RE.test(lbFields.work_status.value) || lbFields.work_status.value === suggested) return;
  lbFields.work_status.value = suggested;
  flashLogbookFieldUpdated(lbFields.work_status);
});

function flashLogbookFieldUpdated(fieldEl) {
  const field = fieldEl.closest(".field") || fieldEl;
  field.classList.remove("field-auto-updated");
  void field.offsetWidth; // restart the flash if this field was already flagged
  field.classList.add("field-auto-updated");
  field.addEventListener("animationend", () => field.classList.remove("field-auto-updated"), { once: true });
}

function cancelLogbookForm() {
  logbookEditingSer = null;
  logbookFormMode = "entry";
  pendingMaintenanceTaskKey = "";
  lbAddCard.style.display = "none";
  document.body.classList.remove("logbook-form-open");
  clearLogbookForm();
}

function openLogbookEditForm(ser) {
  const entry = logbookEntriesCache.find(e => !e.imported && e.ser === ser);
  if (!entry) return;
  logbookEditingSer = ser;
  logbookFormMode = "entry";
  Object.keys(lbFields).forEach(key => { lbFields[key].value = entry[key] || ""; });
  logbookParts = Array.isArray(entry.parts) && entry.parts.length
    ? entry.parts.map(newLogbookPart)
    : entry.spares_used ? [newLogbookPart({ name: entry.spares_used, action: "Used" })] : [];
  lbNoPartsUsed.checked = Boolean(entry.no_parts_used);
  renderLogbookParts();
  clearLogbookFormHighlights();
  setLogbookFormMessage("");
  lbFormHeading.textContent = `Edit Entry ${ser}`;
  openLogbookFormDialog();
  document.body.classList.add("logbook-form-open");
  lbFields.defect.focus();
}

logbookNewEntryBtn.addEventListener("click", () => {
  logbookEditingSer = null;
  logbookFormMode = "entry";
  clearLogbookForm();
  const isMaintenanceRecord = logbookView === "maintenance";
  lbFormHeading.textContent = isMaintenanceRecord ? "Add Completed Maintenance" : "Add Logbook Entry";
  if (isMaintenanceRecord) {
    const today = new Date().toISOString().slice(0, 10);
    lbFields.date_occurred.value = today;
    lbFields.completed_on.value = today;
    lbFields.work_status.value = "Completed";
  }
  lbFields.record_type.value = isMaintenanceRecord ? "maintenance" : "defect";
  lbFields.undertaken_by.value = currentUser?.username || "";
  lbFields.reported_by.value = currentUser?.username || "";
  openLogbookFormDialog();
  document.body.classList.add("logbook-form-open");
  lbFields.defect.focus();
});

lbAddCancelBtn.addEventListener("click", cancelLogbookForm);
lbAddCard.querySelectorAll("[data-logbook-form-close]").forEach(button => {
  button.addEventListener("click", cancelLogbookForm);
});

lbAddSaveBtn.addEventListener("click", async () => {
  const fields = {};
  Object.keys(lbFields).forEach(key => { fields[key] = lbFields[key].value.trim(); });
  fields.parts = collectLogbookParts();
  fields.no_parts_used = lbNoPartsUsed.checked;

  clearLogbookFormHighlights();
  flagIncompleteRecordSteps(fields, logbookFormMode === "maintenance-completion" || fields.work_status === "Completed");

  if (!logbookEditingSer && !fields.defect) {
    setLogbookFormMessage("Work / defect is required.");
    highlightLogbookField(lbFields.defect);
    return;
  }

  const isClosingWork = logbookFormMode === "maintenance-completion" || fields.work_status === "Completed";
  if (isClosingWork && !fields.actual_work) {
    setLogbookFormMessage("Record the actual work completed before setting Record status to Completed.");
    highlightLogbookField(lbFields.actual_work);
    return;
  }
  if (isClosingWork && fields.verification_result === "Not verified") {
    setLogbookFormMessage("Select the test Result before setting Record status to Completed.");
    highlightLogbookField(lbFields.verification_result);
    return;
  }
  if (isClosingWork && !fields.parts.length && !fields.no_parts_used) {
    setLogbookFormMessage("Add each part used, or check “No parts or consumables were used”, before setting Record status to Completed.");
    highlightLogbookField(document.getElementById("lb-parts-editor"));
    return;
  }
  // Setting Record status to Completed is what closes the record out --
  // completed_on is what the status badge actually keys off, so stamp it
  // automatically rather than leaving the record looking unresolved just
  // because the technician didn't also think to fill in a separate date.
  if (isClosingWork && logbookFormMode !== "maintenance-completion" && !fields.completed_on) {
    fields.completed_on = new Date().toISOString().slice(0, 10);
    lbFields.completed_on.value = fields.completed_on;
  }

  setLogbookFormMessage("");
  lbAddSaveBtn.disabled = true;
  try {
    if (logbookFormMode === "maintenance-completion") {
      const res = await fetch(API_BASE + "/maintenance/complete", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify({
          task_key: pendingMaintenanceTaskKey,
          completed_date: fields.completed_on || fields.date_occurred,
          completion_details: fields,
        }),
      });
      if (handleUnauthorized(res)) return;
      const data = await res.json();
      if (!data.success) throw new Error(data.message || "Could not complete maintenance");
      renderMaintenanceReminders(data);
      if (maintenanceScreen.style.display === "flex") renderMaintenancePage(data);
      if (!maintenanceDetailOverlay.hidden) closeMaintenanceDetail();
      // The popup is about to close, so the confirmation belongs on the page
      // behind it (#logbook-message), not the in-popup message that's just
      // about to disappear with it.
      logbookMessage.textContent = "";
      showPageToast(`${data.message}. Full repair record saved.`);
      showLogbookStockWarnings(data);
      cancelLogbookForm();
      loadLogbook();
      return;
    }
    const endpoint = logbookEditingSer ? "/logbook/update" : "/logbook/add";
    const body = { ...fields };
    if (logbookEditingSer) body.ser = logbookEditingSer;

    const res = await fetch(API_BASE + endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify(body),
    });
    if (handleUnauthorized(res)) return;
    const data = await res.json();
    if (data.success) {
      logbookMessage.textContent = "";
      showPageToast(data.message);
      showLogbookStockWarnings(data);
      cancelLogbookForm();
      loadLogbook();
    } else {
      // The popup stays open on failure (so the technician can fix and
      // retry) — the message has to be the in-popup one, or it's invisible
      // behind the popup exactly like the bug this replaced.
      setLogbookFormMessage(data.message || "Could not save this entry.");
    }
  } catch (err) {
    setLogbookFormMessage("Connection error: " + err.message);
  } finally {
    lbAddSaveBtn.disabled = false;
  }
});

// Spares stock that a Logbook change could not take in full (the server never
// lets stock go below zero) stays on the page until the next change.
function showLogbookStockWarnings(data) {
  const warnings = Array.isArray(data?.stock_warnings) ? data.stock_warnings : [];
  if (!warnings.length) return;
  logbookMessage.className = "auth-message error";
  logbookMessage.textContent = `Stock check needed: ${warnings.join(" ")}`;
  if (logbookScreen.style.display !== "flex") showPageToast(logbookMessage.textContent);
}

async function deleteLogbookEntry(ser) {
  if (!window.confirm(`Delete logbook record #${ser}? This cannot be undone.`)) return;
  // Invalidate any poll that started before this mutation. Its response may
  // contain the row being deleted, so it must never overwrite the post-delete
  // view or cache.
  logbookMutationVersion += 1;
  try {
    const res = await fetch(API_BASE + "/logbook/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ ser }),
    });
    if (handleUnauthorized(res)) return;
    const data = await res.json();
    logbookMessage.className = data.success ? "auth-message" : "auth-message error";
    logbookMessage.textContent = data.success ? "" : data.message;
    if (data.success) {
      showPageToast(data.message || "Record deleted");
      showLogbookStockWarnings(data);
      logbookEntriesCache = logbookEntriesCache.filter(entry => String(entry.ser) !== String(ser));
      renderLogbookEntries(logbookEntriesCache);
      logbookRenderSignature = "";
      await loadLogbook({ silent: true, forceRender: true });
    }
  } catch (err) {
    logbookMessage.className = "auth-message error";
    logbookMessage.textContent = "Connection error: " + err.message;
  }
}

logbookPrevMonth.addEventListener("click", () => {
  logbookPage = 1;
  logbookMonth--;
  if (logbookMonth < 1) { logbookMonth = 12; logbookYear--; }
  loadLogbook();
});
logbookNextMonth.addEventListener("click", () => {
  logbookPage = 1;
  logbookMonth++;
  if (logbookMonth > 12) { logbookMonth = 1; logbookYear++; }
  loadLogbook();
});

// ==================== DOCUMENTS ====================

// Document library: GET /documents lists the files (plus the built-in faults
// workbook); upload, rename and delete need the "documents.manage" permission
// (administrators hold it), which the server checks on every request.
const docState = {
  category: "all",       // all | document | video | presentation | photo | media
  untitled: false,       // only files that still need a proper title
  sort: "recent",
  view: "list",
  allowed: [],           // upload types the server accepts, e.g. [".pdf"]
  loaded: false,
};
const docDrawer = document.getElementById("doc-drawer");
const docUploadDialog = document.getElementById("doc-upload-dialog");
const docRenameDialog = document.getElementById("doc-rename-dialog");
const docDeleteDialog = document.getElementById("doc-delete-dialog");
const docFileInput = document.getElementById("doc-file-input");
const docUploadAdd = document.getElementById("doc-upload-add");
let docDialogOpener = null;  // control to return focus to when a dialog closes
let docPendingUploads = [];
let docUploadBusy = false;
let docTarget = null;        // file being renamed or deleted
let docBusy = false;

const DOC_ICONS = {
  doc: '<path d="M6 3h8l5 5v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
  sheet: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 9h16M4 15h16M10 3v18"/>',
  video: '<rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3z"/>',
  slides: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M12 16v4M8 20h8"/>',
  image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-9 9"/>',
  alert: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>',
  open: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  download: '<path d="M12 4v11M7 10l5 5 5-5M4 20h16"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
  remove: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
};
const docSvg = name => `<svg viewBox="0 0 24 24" aria-hidden="true">${DOC_ICONS[name]}</svg>`;
// File format -> [format family (colour and legend), readable name, icon].
const DOC_FORMATS = {
  pdf: ["pdf", "PDF", "doc"], doc: ["word", "Word", "doc"], docx: ["word", "Word", "doc"], txt: ["text", "Text", "doc"],
  xls: ["excel", "Excel", "sheet"], xlsx: ["excel", "Excel", "sheet"], ppt: ["slides", "PowerPoint", "slides"], pptx: ["slides", "PowerPoint", "slides"],
  mp4: ["video", "Video", "video"], mov: ["video", "Video", "video"], avi: ["video", "Video", "video"], mkv: ["video", "Video", "video"], webm: ["video", "Video", "video"],
  jpg: ["photo", "Photo", "image"], jpeg: ["photo", "Photo", "image"], png: ["photo", "Photo", "image"], gif: ["photo", "Photo", "image"], webp: ["photo", "Photo", "image"],
};
const DOC_CATEGORIES = [["all", "All files"], ["document", "Manuals"], ["video", "Videos"], ["presentation", "Presentations"], ["photo", "Photos & drawings"]];
const DOC_CATEGORY_CHIP = { document: ["Manual", "blue"], video: ["Video", "purple"], presentation: ["Slides", "orange"], photo: ["Photo", "teal"] };
const DOC_CATEGORY_LONG = { document: "Manuals & documents", video: "Videos", presentation: "Presentations", photo: "Photos & drawings" };
const DOC_EMPTY = {
  all: ["The library is empty", "Upload manuals, videos, presentations or photos to share them with the team."],
  document: ["No documents yet", "Upload technical manuals and reference sheets to start the library."],
  video: ["No videos yet", "Upload procedure or walkthrough videos so technicians can follow along."],
  presentation: ["No presentations yet", "Training decks and briefing slides you upload will appear here."],
  photo: ["No photos or drawings yet", "Add equipment photos, wiring drawings and panel layouts to help identify parts during maintenance."],
  media: ["No videos or photos yet", "Videos and photos you upload will appear here."],
};
// The IETM import (scripts/import_ietm_manuals.py) names files it could not
// identify "... (unidentified -- please rename)" or "(unmapped -- please rename)".
const DOC_PLACEHOLDER_RE = /\s*\((?:unidentified|unmapped) -- please rename\)\s*$/i;

const docCanManage = () => hasPermission("documents.manage");
const docType = file => String(file.type || "").toLowerCase();
const docFormat = file => DOC_FORMATS[docType(file)] || ["other", docType(file).toUpperCase() || "File", "doc"];
const docNeedsTitle = file => !file.imported && !file.fixed && DOC_PLACEHOLDER_RE.test(String(file.name || ""));
const docTitle = file => String(file.name || "Untitled document").replace(DOC_PLACEHOLDER_RE, "").trim() || "Untitled document";
const docKey = file => (file.fixed ? `fixed:${file.url}` : `id:${file.id}`);
const docFind = key => documentsCache.find(file => docKey(file) === key);

function isQuestScreenRecording(file) {
  return String(file?.source || "").trim().toLowerCase() === "quest live screen recording";
}

function documentCategory(file) {
  const type = docType(file);
  if (["mp4", "mov", "avi", "mkv", "webm"].includes(type)) return "video";
  if (["ppt", "pptx"].includes(type)) return "presentation";
  if (["jpg", "jpeg", "png", "gif", "webp"].includes(type)) return "photo";
  return "document";
}

function docSize(bytes) {
  if (bytes === null || bytes === undefined || !Number.isFinite(Number(bytes))) return "";
  const value = Number(bytes);
  if (value === 0) return "0 KB";
  if (value >= 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(value / 1024))} KB`;
}

// uploaded_at is "YYYY-MM-DD HH:MM" in the server's local time.
function docDate(file) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(file.uploaded_at || ""));
  return match ? new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])) : null;
}
const DOC_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function docDateLabel(file, long = false) {
  const date = docDate(file);
  if (!date) return "";
  const label = `${date.getDate()} ${DOC_MONTHS[date.getMonth()]} ${date.getFullYear()}`;
  if (long) return label;
  const today = new Date();
  const days = Math.round((new Date(today.getFullYear(), today.getMonth(), today.getDate()) - date) / 86400000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days > 1 && days < 7) return `${days} days ago`;
  return label;
}

function docTile(file, size = "") {
  const [family, , icon] = docFormat(file);
  return `<span class="doc-tile doc-fmt--${family} ${size}" aria-hidden="true">${docSvg(icon)}<em>${escapeHtml(docType(file).toUpperCase() || "FILE")}</em></span>`;
}
const docChip = (label, tone) => `<span class="wp-chip doc-chip doc-chip--${tone}">${escapeHtml(label)}</span>`;
const docCategoryChip = (file, long = false) => {
  const category = documentCategory(file);
  return docChip(long ? DOC_CATEGORY_LONG[category] : DOC_CATEGORY_CHIP[category][0], DOC_CATEGORY_CHIP[category][1]);
};

function docHighlight(text) {
  const safe = escapeHtml(text);
  const query = (documentsSearch.value || "").trim();
  if (!query) return safe;
  const pattern = escapeHtml(query).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return safe.replace(new RegExp(`(${pattern})`, "ig"), "<mark>$1</mark>");
}

function openDocuments() {
  documentsMessage.textContent = "";
  closeDocumentDialogs();
  try {
    const saved = localStorage.getItem(`navika-docs-view:${currentUser?.username || ""}`);
    if (saved === "list" || saved === "grid") docState.view = saved;
  } catch (_) {}
  // Show the current person's controls straight away, then refresh the list.
  document.getElementById("doc-upload-open").hidden = !docCanManage();
  if (docState.loaded) renderDocuments(documentsCache);
  loadDocuments();
}

async function loadDocuments() {
  const sessionGeneration = assistantConversationGeneration;
  if (!docState.loaded) document.getElementById("doc-view").innerHTML = '<div class="wp-empty">Loading the document library…</div>';
  try {
    const res = await fetch(API_BASE + "/documents");
    if (handleUnauthorized(res)) return;
    const data = await res.json();
    if (!docState.loaded && res.ok && data.success !== false && sessionGeneration === assistantConversationGeneration && currentUser) {
      renderDocuments((data.files || []).filter(file => !isQuestScreenRecording(file)));
    }
    const imported = await getImportedPresentation(["documents", "reports"]);
    if (sessionGeneration !== assistantConversationGeneration || !currentUser) return;
    if (!res.ok || data.success === false) throw new Error(data.message || "The library could not be loaded");
    docState.allowed = Array.isArray(data.allowed_extensions) ? data.allowed_extensions : [];
    docState.loaded = true;
    documentsMessage.textContent = imported.error;
    // Quest captures belong to the Technical Library's reference-video view.
    // Keep normal training videos in Documents, but do not mix a technician's
    // live screen recordings into the document register.
    renderDocuments([...(data.files || []).filter(file => !isQuestScreenRecording(file)), ...imported.documents]);
  } catch (err) {
    if (sessionGeneration !== assistantConversationGeneration || !currentUser) return;
    documentsMessage.className = "auth-message doc-message error";
    documentsMessage.textContent = `The document library could not be loaded: ${err.message}`;
    if (!docState.loaded) document.getElementById("doc-view").innerHTML = "";
  }
}

function docMatches(file) {
  const category = documentCategory(file);
  if (docState.untitled && !docNeedsTitle(file)) return false;
  if (docState.category === "media" && !["video", "photo"].includes(category)) return false;
  if (!["all", "media"].includes(docState.category) && category !== docState.category) return false;
  const query = (documentsSearch.value || "").trim().toLowerCase();
  if (!query) return true;
  const [, formatName] = docFormat(file);
  return `${file.name || ""} ${docType(file)} ${formatName} ${(file.tags || []).join(" ")} ${file.provenance?.source_name || ""}`.toLowerCase().includes(query);
}

function docSorted(files) {
  const byName = (a, b) => docTitle(a).localeCompare(docTitle(b), undefined, { sensitivity: "base" });
  return [...files].sort((a, b) => {
    if (docState.sort === "name") return byName(a, b);
    if (docState.sort === "size") {
      const sa = a.size_bytes ?? -1, sb = b.size_bytes ?? -1;
      return sb - sa || byName(a, b);
    }
    // Newest first; files with no upload date go last.
    return String(b.uploaded_at || "").localeCompare(String(a.uploaded_at || "")) || byName(a, b);
  });
}

function renderDocuments(files) {
  documentsCache = files;
  const canManage = docCanManage();
  const counts = { all: files.length, document: 0, video: 0, presentation: 0, photo: 0 };
  files.forEach(file => { counts[documentCategory(file)] += 1; });
  const untitled = files.filter(docNeedsTitle).length;
  const media = counts.video + counts.photo;

  document.getElementById("doc-upload-open").hidden = !canManage;
  document.getElementById("doc-kpi-all").textContent = String(counts.all);
  document.getElementById("doc-kpi-document").textContent = String(counts.document);
  document.getElementById("doc-kpi-media").textContent = String(media);
  document.getElementById("doc-kpi-media-note").textContent = media ? "Ready to watch or view" : "None uploaded yet";
  document.getElementById("doc-kpi-untitled").textContent = String(untitled);
  const activeKpi = docState.untitled ? "untitled" : ["all", "document", "media"].includes(docState.category) ? docState.category : "";
  document.querySelectorAll("[data-doc-kpi]").forEach(card => {
    const active = card.dataset.docKpi === activeKpi;
    card.classList.toggle("is-active", active);
    card.setAttribute("aria-pressed", String(active));
  });

  const alert = document.getElementById("doc-title-alert");
  alert.hidden = !untitled || docState.untitled;
  document.getElementById("doc-title-alert-text").innerHTML = `<b>${untitled} ${untitled === 1 ? "file needs" : "files need"} a proper title.</b> ${untitled === 1 ? "It was" : "They were"} uploaded with a placeholder name, so nobody will find ${untitled === 1 ? "it" : "them"} by searching.`;
  document.getElementById("doc-title-alert-btn").textContent = untitled === 1 ? "Show this file" : "Show these files";

  document.getElementById("doc-tabs").innerHTML = DOC_CATEGORIES.map(([key, label]) => {
    const active = docState.category === key;
    return `<button type="button" data-doc-category="${key}" class="${active ? "active" : ""}" aria-pressed="${active}">${label}<i>${counts[key]}</i></button>`;
  }).join("");
  document.getElementById("doc-sort").value = docState.sort;
  document.querySelectorAll("[data-doc-view]").forEach(button => {
    const active = button.dataset.docView === docState.view;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  document.getElementById("doc-foot-note").textContent = canManage ? "Click a document to see its details" : "Only administrators and people with the Documents permission can upload, rename or delete files";

  renderDocumentList();
  renderDocumentRail(files);
}

function docActions(file, { compact = false } = {}) {
  const canManage = docCanManage() && !file.imported;
  const title = docTitle(file);
  let main = "";
  if (!compact && !file.record_only) {
    main = docNeedsTitle(file) && canManage
      ? `<button type="button" class="doc-mini-btn doc-mini-btn--warn" data-doc-rename="${escapeHtml(docKey(file))}">${docSvg("edit")}Add title</button>`
      : file.missing
        ? `<span class="doc-mini-btn is-disabled" aria-disabled="true" title="The stored file is missing">${docSvg("open")}Open</span>`
        : `<a class="doc-mini-btn" href="${escapeHtml(file.url)}" target="_blank" rel="noopener" data-doc-open="${escapeHtml(docKey(file))}">${docSvg("open")}Open</a>`;
  }
  const remove = canManage && !file.fixed
    ? `<button type="button" class="wp-ib wp-ib--danger" data-doc-delete="${escapeHtml(docKey(file))}" aria-label="Delete ${escapeHtml(title)}" title="Delete">${docSvg("remove")}</button>`
    : "";
  return `<div class="doc-row-actions">${main}<button type="button" class="wp-ib" data-doc-details="${escapeHtml(docKey(file))}" aria-label="Details for ${escapeHtml(title)}" title="Details">${docSvg("eye")}</button>${remove}</div>`;
}

function renderDocumentList() {
  const view = document.getElementById("doc-view");
  const all = documentsCache;
  const files = docSorted(filterLibrarySource("Documents", all, "doc-view", renderDocumentList, "local").filter(docMatches));
  const query = (documentsSearch.value || "").trim();
  const filterName = docState.untitled ? "Need a title" : docState.category === "media" ? "Videos & photos" : "";
  document.getElementById("doc-count").innerHTML = `Showing ${files.length} of ${all.length} files${filterName ? `<span class="doc-filter-chip">${filterName}<button type="button" data-doc-clear-filter aria-label="Show all files">&times;</button></span>` : ""}`;

  if (!files.length) {
    const canManage = docCanManage();
    const [title, text] = query
      ? [`Nothing matches "${query}"`, "Check the spelling, try a shorter word, or switch to All files."]
      : docState.untitled ? ["Every file has a title", "All documents in the library can be found by search."] : DOC_EMPTY[docState.category] || DOC_EMPTY.all;
    const action = query ? '<button type="button" class="wp-btn" data-doc-clear-search>Clear search</button>'
      : docState.untitled ? '<button type="button" class="wp-btn" data-doc-clear-filter>Show all files</button>'
      : canManage ? '<button type="button" class="wp-btn wp-btn--primary" data-doc-upload>Upload files</button>' : "";
    view.innerHTML = `<div class="wp-empty doc-empty"><b>${escapeHtml(title)}</b><p>${escapeHtml(text)}</p>${action}</div>`;
    return;
  }

  if (docState.view === "grid") {
    view.innerHTML = `<div class="doc-grid">${files.map(file => {
      const [family] = docFormat(file);
      const meta = [docSize(file.size_bytes), docDateLabel(file) || "Date not recorded"].filter(Boolean).join(" · ");
      return `<article class="doc-card doc-fmt--${family}" data-doc-key="${escapeHtml(docKey(file))}" tabindex="0" role="button" aria-label="Details for ${escapeHtml(docTitle(file))}">
        <div class="doc-cover">${docNeedsTitle(file) ? docChip("Needs a title", "amber") : file.missing ? docChip("File missing", "red") : docChip(docType(file).toUpperCase() || "FILE", DOC_CATEGORY_CHIP[documentCategory(file)][1])}<div class="doc-page"><i></i><s></s><s></s><s></s><s></s><s></s><s></s></div></div>
        <div><h3>${docHighlight(docTitle(file))}</h3>${libraryBadge(file)}<div class="doc-meta">${escapeHtml(docCategoryChipText(file))}</div></div>
        <div class="doc-card-foot"><span class="doc-meta">${escapeHtml(meta)}</span>${docActions(file, { compact: true })}</div>
      </article>`;
    }).join("")}</div>`;
    return;
  }

  view.innerHTML = `<div class="doc-table-wrap"><table class="doc-table">
    <thead><tr><th>Document</th><th class="doc-col-type">Category</th><th class="doc-col-size">Size</th><th class="doc-col-date">Added</th><th class="doc-col-actions">Actions</th></tr></thead>
    <tbody>${files.map(file => {
      const [, formatName] = docFormat(file);
      const added = docDateLabel(file);
      const size = docSize(file.size_bytes);
      const detail = [formatName, file.fixed ? "Built into NAVIKA" : ""].filter(Boolean).join(" · ");
      return `<tr data-doc-key="${escapeHtml(docKey(file))}" tabindex="0">
        <td><div class="doc-cell">${docTile(file)}<div class="doc-cell-text"><b>${docHighlight(docTitle(file))}</b><small>${escapeHtml(detail)}</small>${libraryBadge(file)}</div>${docNeedsTitle(file) ? docChip("Needs a title", "amber") : ""}${file.missing ? docChip("File missing", "red") : ""}</div></td>
        <td class="doc-col-type">${docCategoryChip(file)}</td>
        <td class="doc-col-size">${size ? escapeHtml(size) : '<span class="doc-muted">Not recorded</span>'}</td>
        <td class="doc-col-date">${added ? `<span class="doc-date">${escapeHtml(added)}</span>` : '<span class="doc-muted">Not recorded</span>'}</td>
        <td class="doc-col-actions">${docActions(file)}</td>
      </tr>`;
    }).join("")}</tbody>
  </table></div>`;
}
const docCategoryChipText = file => DOC_CATEGORY_LONG[documentCategory(file)];

function renderDocumentRail(files) {
  const families = {};
  files.forEach(file => { const [family, name] = docFormat(file); (families[family] = families[family] || { name, count: 0 }).count += 1; });
  const entries = Object.entries(families).sort((a, b) => b[1].count - a[1].count);
  let start = 0;
  const stops = entries.map(([family, info]) => {
    const end = start + info.count / Math.max(1, files.length) * 360;
    const stop = `var(--doc-fmt-${family}) ${start}deg ${end}deg`;
    start = end;
    return stop;
  }).join(",");
  const donut = document.getElementById("doc-donut");
  donut.style.background = files.length ? `conic-gradient(${stops})` : "var(--doc-empty-ring)";
  donut.setAttribute("aria-label", entries.map(([, info]) => `${info.name}: ${info.count}`).join(", ") || "No files");
  donut.setAttribute("role", "img");
  document.getElementById("doc-donut-total").textContent = String(files.length);
  document.getElementById("doc-format-note").textContent = `What the ${files.length} ${files.length === 1 ? "file is" : "files are"} saved as`;
  document.getElementById("doc-legend").innerHTML = entries.map(([family, info]) => `<div><i style="background:var(--doc-fmt-${family})"></i>${escapeHtml(info.name)}<b>${info.count}</b></div>`).join("") || '<span class="doc-muted">No files yet</span>';
  const recent = docSorted(files.filter(file => docDate(file))).slice(0, 4);
  document.getElementById("doc-recent").innerHTML = recent.map(file => `<button type="button" class="doc-recent-item" data-doc-details="${escapeHtml(docKey(file))}">${docTile(file, "doc-tile--sm")}<span><b>${escapeHtml(docTitle(file))}</b><small>${escapeHtml([docDateLabel(file), docSize(file.size_bytes)].filter(Boolean).join(" · "))}</small></span></button>`).join("")
    || '<p class="doc-muted">Nothing uploaded yet.</p>';
}

// ---- Dialog helpers: native <dialog> (Escape, focus trap); focus returns to
// the control that opened it, or to that file's row after a re-render.
function docShow(dialog, opener) {
  // Rename / Delete opened from the drawer return focus to what opened the drawer.
  const fromDrawer = opener && docDrawer.contains(opener) && docDialogOpener;
  if (!fromDrawer) docDialogOpener = opener ? { element: opener, key: opener.closest("[data-doc-key]")?.dataset.docKey || opener.dataset.docDetails || "" } : null;
  [docDrawer, docUploadDialog, docRenameDialog, docDeleteDialog].forEach(other => { if (other !== dialog && other.open) other.close(); });
  if (!dialog.open) dialog.showModal();
}
function docRestoreFocus() {
  if ([docDrawer, docUploadDialog, docRenameDialog, docDeleteDialog].some(dialog => dialog.open)) return;
  const opener = docDialogOpener;
  docDialogOpener = null;
  if (!opener) return;
  if (opener.element?.isConnected) return opener.element.focus();
  const row = opener.key && document.querySelector(`#doc-view [data-doc-key="${CSS.escape(opener.key)}"]`);
  (row || document.getElementById("documents-search")).focus();
}
function closeDocumentDialogs() {
  [docDrawer, docUploadDialog, docRenameDialog, docDeleteDialog].forEach(dialog => { if (dialog.open) dialog.close(); });
}

// ---- Details drawer
function openDocumentDetails(key, opener) {
  const file = docFind(key);
  if (!file) return;
  const canManage = docCanManage() && !file.imported;
  const title = docTitle(file);
  const [, formatName] = docFormat(file);
  const size = docSize(file.size_bytes);
  const facts = [
    ["File type", `${formatName} (${docType(file).toUpperCase() || "unknown"})`],
    ["Size", size || "Not recorded"],
    ["Added", docDateLabel(file, true) || "Not recorded"],
    ["Added by", file.fixed ? "Built into NAVIKA" : (file.uploaded_by || "Not recorded")],
  ];
  if (file.source) facts.push(["Source", file.source, true]);
  if (Array.isArray(file.tags) && file.tags.length) facts.push(["Tags", file.tags.join(", "), true]);
  const manage = canManage && !file.fixed
    ? `<div class="doc-drawer-pair"><button type="button" class="wp-btn" data-doc-rename="${escapeHtml(key)}">${docSvg("edit")}${docNeedsTitle(file) ? "Add title" : "Rename"}</button><button type="button" class="doc-link-danger" data-doc-delete="${escapeHtml(key)}">Delete document</button></div>`
    : "";
  const note = file.imported ? importedFacts(file) + (file.record_data ? importedRecordBody(file.record_data) : "") : file.fixed
    ? `<div class="doc-lock">${docSvg("lock")}This reference is built into NAVIKA, so it cannot be renamed or deleted.</div>`
    : canManage ? "" : `<div class="doc-lock">${docSvg("lock")}Only administrators and people with the Documents permission can rename or delete documents.</div>`;
  document.getElementById("doc-drawer-body").innerHTML = `
    <div class="wp-modal-head"><span class="wp-eyebrow">Document details</span><button type="button" class="wp-x" data-doc-close aria-label="Close">&times;</button></div>
    <div class="doc-drawer-head">${docTile(file, "doc-tile--lg")}<div><h2 id="doc-drawer-title">${escapeHtml(title)}</h2><div class="doc-chips">${docCategoryChip(file, true)}${docNeedsTitle(file) ? docChip("Needs a title", "amber") : ""}${file.missing ? docChip("File missing", "red") : ""}</div></div></div>
    ${docNeedsTitle(file) ? `<div class="doc-warn">${docSvg("alert")}<div>This file still has its placeholder name ("${escapeHtml(file.name)}"). ${canManage ? "Add the title printed on its cover so the team can find it." : "Ask an administrator to give it a proper title."}</div></div>` : ""}
    ${file.missing ? `<div class="doc-warn doc-warn--red">${docSvg("alert")}<div>The stored file is missing from the server, so it cannot be opened. ${canManage ? "Upload it again, then delete this entry." : "Ask an administrator to upload it again."}</div></div>` : ""}
    <div class="doc-cover-preview"><small>NAVIKA technical library</small><b>${escapeHtml(title)}</b><span>${escapeHtml([formatName, size].filter(Boolean).join(" · "))}</span></div>
    <div class="doc-facts">${facts.map(([label, value, wide]) => `<div class="${wide ? "doc-wide" : ""}"><small>${escapeHtml(label)}</small><span class="${/^Not recorded$/.test(value) ? "doc-muted" : ""}">${escapeHtml(value)}</span></div>`).join("")}</div>
    ${note}
    <div class="doc-drawer-foot">
      ${file.missing || file.record_only ? "" : `<a class="wp-btn wp-btn--primary" href="${escapeHtml(file.url)}" target="_blank" rel="noopener" data-doc-open="${escapeHtml(key)}">${docSvg("open")}Open document</a>
      <a class="wp-btn" href="${escapeHtml(file.url)}" download="${escapeHtml(`${title}.${docType(file)}`)}" data-doc-download="${escapeHtml(key)}">${docSvg("download")}Download</a>`}
      ${manage}
    </div>`;
  docShow(docDrawer, opener);
  docDrawer.querySelector(".wp-x").focus();
  document.querySelectorAll("#doc-view [data-doc-key]").forEach(row => row.classList.toggle("is-selected", row.dataset.docKey === key));
}

// ---- Rename
function openDocumentRename(key, opener) {
  const file = docFind(key);
  if (!file || file.imported || file.fixed || !docCanManage()) return;
  docTarget = file;
  const input = document.getElementById("doc-rename-input");
  input.value = docNeedsTitle(file) ? "" : String(file.name || "");
  document.getElementById("doc-rename-note").innerHTML = docNeedsTitle(file)
    ? `Currently saved as <b>${escapeHtml(file.name)}</b>.`
    : "Change the title shown in the library. The file itself is not changed.";
  docRenameError("");
  docShow(docRenameDialog, opener);
  input.focus();
}
function docRenameError(text) {
  document.getElementById("doc-rename-field").classList.toggle("has-error", Boolean(text));
  document.getElementById("doc-rename-input").setAttribute("aria-invalid", String(Boolean(text)));
  document.getElementById("doc-rename-error").textContent = text;
}
async function saveDocumentRename(event) {
  event.preventDefault();
  if (docBusy || !docTarget) return;
  const name = document.getElementById("doc-rename-input").value.trim();
  if (!name) { docRenameError("Enter the title printed on the cover."); document.getElementById("doc-rename-input").focus(); return; }
  const save = document.getElementById("doc-rename-save");
  docBusy = true;
  save.disabled = true;
  save.textContent = "Saving...";
  try {
    const res = await fetch(API_BASE + "/documents/rename", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ id: docTarget.id, name }),
    });
    if (handleUnauthorized(res)) return;
    if (res.status === 404) throw new Error("Renaming needs the updated NAVIKA server. Restart NAVIKA and try again.");
    if (res.status === 403) throw new Error("You do not have permission to rename documents.");
    const data = await res.json();
    if (!data.success) throw new Error(data.message || "The title could not be saved");
    await loadDocuments();
    docBusy = false;
    docRenameDialog.close();
    showPageToast(data.message || `Title saved: ${name}`);
  } catch (err) {
    docRenameError(err.message.startsWith("Failed to fetch") ? `Connection error: ${err.message}` : err.message);
  } finally {
    docBusy = false;
    save.disabled = false;
    save.textContent = "Save title";
  }
}

// ---- Delete (permanent: the server removes the stored file)
function openDocumentDelete(key, opener) {
  const file = docFind(key);
  if (!file || file.imported || file.fixed || !docCanManage()) return;
  docTarget = file;
  document.getElementById("doc-delete-title").textContent = `Delete "${docTitle(file)}"?`;
  document.getElementById("doc-delete-text").textContent = "It will be removed from the library for the whole team. This cannot be undone.";
  document.getElementById("doc-delete-message").textContent = "";
  docShow(docDeleteDialog, opener);
  docDeleteDialog.querySelector("[data-doc-close]").focus();
}
async function confirmDocumentDelete() {
  if (docBusy || !docTarget) return;
  const button = document.getElementById("doc-delete-confirm");
  const message = document.getElementById("doc-delete-message");
  docBusy = true;
  button.disabled = true;
  button.textContent = "Deleting...";
  message.textContent = "";
  const result = await deleteDocument(docTarget.id);
  docBusy = false;
  button.disabled = false;
  button.textContent = "Delete document";
  if (!result?.success) {
    message.className = "auth-message error";
    message.textContent = result?.message || "The document could not be deleted";
    return;
  }
  docDeleteDialog.close();
  showPageToast("Document deleted");
}

async function deleteDocument(id) {
  try {
    const res = await fetch(API_BASE + "/documents/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ id }),
    });
    if (handleUnauthorized(res)) return { success: false, message: "Your session expired. Please log in again." };
    if (res.status === 403) return { success: false, message: "You do not have permission to delete documents." };
    const data = await res.json();
    if (data.success) await loadDocuments();
    return { success: Boolean(data.success), message: data.message };
  } catch (err) {
    return { success: false, message: "Connection error: " + err.message };
  }
}

// ---- Upload: files are checked here, then sent one at a time through the
// existing /documents/upload with real progress; titles go with each file.
function openDocumentUpload(opener) {
  if (!docCanManage()) return;
  docPendingUploads = [];
  docFileInput.value = "";
  docFileInput.accept = docState.allowed.join(",");
  document.getElementById("doc-uploads").innerHTML = "";
  document.getElementById("doc-upload-message").textContent = "";
  const names = [...new Set(docState.allowed.map(ext => (DOC_FORMATS[ext.replace(/^\./, "")] || [, ext.replace(/^\./, "").toUpperCase()])[1]))];
  document.getElementById("doc-accepted").textContent = names.length ? `Accepted: ${names.join(", ")} (${docState.allowed.join(" ")})` : "Accepted file types could not be loaded";
  docUpdateUploadButton();
  docShow(docUploadDialog, opener);
  document.getElementById("doc-drop").focus();
}

function docAddFiles(fileList) {
  [...fileList].forEach(file => {
    const ext = `.${(file.name.split(".").pop() || "").toLowerCase()}`;
    const entry = { file, ext, title: file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim(), status: "ready", error: "" };
    if (!docState.allowed.includes(ext)) { entry.status = "rejected"; entry.error = `Not accepted: ${ext === "." ? "no file type" : ext} files cannot be uploaded`; }
    else if (!file.size) { entry.status = "rejected"; entry.error = "Not accepted: the file is empty"; }
    docPendingUploads.push(entry);
  });
  renderDocumentUploads();
}

function renderDocumentUploads() {
  document.getElementById("doc-uploads").innerHTML = docPendingUploads.map((entry, index) => {
    const pseudo = { type: entry.ext.replace(/^\./, "") };
    const status = { ready: "Ready", rejected: "Not accepted", uploading: `Uploading ${entry.progress || 0}%`, done: "Added", failed: "Failed" }[entry.status];
    const category = DOC_CATEGORY_LONG[documentCategory(pseudo)];
    return `<div class="doc-upload-row is-${entry.status}">
      ${docTile(pseudo)}
      <div class="doc-upload-main">
        <input value="${escapeHtml(entry.title)}" data-doc-upload-title="${index}" aria-label="Title for ${escapeHtml(entry.file.name)}" ${entry.status === "ready" ? "" : "disabled"}>
        <small>${escapeHtml(entry.file.name)} · ${escapeHtml(docSize(entry.file.size) || "0 KB")} · goes to ${escapeHtml(category)}</small>
        ${entry.error ? `<small class="doc-upload-error">${escapeHtml(entry.error)}</small>` : ""}
        <div class="doc-progress" aria-hidden="true"><i style="width:${entry.status === "done" ? 100 : entry.progress || 0}%"></i></div>
      </div>
      <div class="doc-upload-side"><span class="doc-upload-status">${status}</span>${["ready", "rejected", "failed"].includes(entry.status) && !docUploadBusy ? `<button type="button" class="doc-upload-remove" data-doc-upload-remove="${index}" aria-label="Remove ${escapeHtml(entry.file.name)}">&times;</button>` : ""}</div>
    </div>`;
  }).join("");
  docUpdateUploadButton();
}

function docUpdateUploadButton() {
  const ready = docPendingUploads.filter(entry => entry.status === "ready").length;
  docUploadAdd.disabled = docUploadBusy || !ready;
  docUploadAdd.textContent = docUploadBusy ? "Adding..." : ready > 1 ? `Add ${ready} files` : "Add to library";
}

function docUploadOne(entry) {
  return new Promise(resolve => {
    const form = new FormData();
    form.append("display_name", entry.title.trim());
    form.append("doc_file", entry.file);
    const request = new XMLHttpRequest();
    request.open("POST", API_BASE + "/documents/upload");
    Object.entries(authHeaders()).forEach(([name, value]) => request.setRequestHeader(name, value));
    request.upload.onprogress = event => {
      if (!event.lengthComputable) return;
      entry.progress = Math.min(99, Math.round(event.loaded / event.total * 100));
      const bar = document.querySelector(`#doc-uploads .doc-upload-row:nth-child(${docPendingUploads.indexOf(entry) + 1})`);
      if (bar) { bar.querySelector(".doc-progress i").style.width = `${entry.progress}%`; bar.querySelector(".doc-upload-status").textContent = `Uploading ${entry.progress}%`; }
    };
    request.onload = () => {
      let data = {};
      try { data = JSON.parse(request.responseText); } catch (_) {}
      if (request.status === 401) { handleUnauthorized({ status: 401 }); return resolve({ success: false, message: "Your session expired. Please log in again." }); }
      if (request.status === 403) return resolve({ success: false, message: "You do not have permission to upload documents." });
      resolve({ success: request.status < 400 && Boolean(data.success), message: data.message || data.detail || `Upload failed (${request.status})` });
    };
    request.onerror = () => resolve({ success: false, message: "Connection error: the file could not be sent" });
    request.send(form);
  });
}

async function addDocumentUploads() {
  if (docUploadBusy) return;
  const queue = docPendingUploads.filter(entry => entry.status === "ready");
  if (!queue.length) return;
  docUploadBusy = true;
  document.getElementById("doc-upload-message").textContent = "";
  let added = 0;
  for (const entry of queue) {
    entry.status = "uploading";
    entry.progress = 0;
    renderDocumentUploads();
    const result = await docUploadOne(entry);
    entry.status = result.success ? "done" : "failed";
    entry.error = result.success ? "" : result.message;
    if (result.success) added += 1;
    renderDocumentUploads();
  }
  docUploadBusy = false;
  renderDocumentUploads();
  if (added) { docState.sort = "recent"; docState.category = "all"; docState.untitled = false; await loadDocuments(); }
  const failed = queue.length - added;
  if (!failed) {
    docUploadDialog.close();
    showPageToast(`${added} ${added === 1 ? "file" : "files"} added to the library`);
    return;
  }
  const message = document.getElementById("doc-upload-message");
  message.className = "auth-message error";
  message.textContent = added
    ? `${added} ${added === 1 ? "file was" : "files were"} added. ${failed} could not be uploaded; see the reason on each file.`
    : "The files could not be uploaded. See the reason on each file.";
}

// ---- Events
documentsScreen.addEventListener("click", event => {
  const target = event.target;
  const pick = attribute => target.closest(`[${attribute}]`);
  let element;
  if ((element = pick("data-doc-close"))) { if (!docBusy && !docUploadBusy) element.closest("dialog")?.close(); return; }
  if (pick("data-doc-upload")) return openDocumentUpload(pick("data-doc-upload"));
  if ((element = pick("data-doc-open"))) { showPageToast(`Opening ${docTitle(docFind(element.dataset.docOpen) || {})}`); return; }
  if ((element = pick("data-doc-download"))) { showPageToast(`Downloading ${docTitle(docFind(element.dataset.docDownload) || {})}`); return; }
  if ((element = pick("data-doc-rename"))) return openDocumentRename(element.dataset.docRename, element);
  if ((element = pick("data-doc-delete"))) return openDocumentDelete(element.dataset.docDelete, element);
  if ((element = pick("data-doc-details"))) return openDocumentDetails(element.dataset.docDetails, element);
  if (pick("data-doc-clear-filter")) { docState.untitled = false; if (docState.category === "media") docState.category = "all"; return renderDocuments(documentsCache); }
  if (pick("data-doc-clear-search")) { documentsSearch.value = ""; return renderDocumentList(); }
  if ((element = pick("data-doc-category"))) { docState.category = element.dataset.docCategory; return renderDocuments(documentsCache); }
  if ((element = pick("data-doc-kpi"))) {
    const kpi = element.dataset.docKpi;
    docState.untitled = kpi === "untitled";
    docState.category = kpi === "untitled" ? "all" : kpi;
    return renderDocuments(documentsCache);
  }
  if ((element = pick("data-doc-view"))) {
    docState.view = element.dataset.docView;
    try { localStorage.setItem(`navika-docs-view:${currentUser?.username || ""}`, docState.view); } catch (_) {}
    return renderDocuments(documentsCache);
  }
  if ((element = pick("data-doc-upload-remove"))) { docPendingUploads.splice(Number(element.dataset.docUploadRemove), 1); return renderDocumentUploads(); }
  if ((element = target.closest("#doc-view [data-doc-key]")) && !target.closest("a,button")) return openDocumentDetails(element.dataset.docKey, element);
});
documentsScreen.addEventListener("keydown", event => {
  const row = event.target.closest?.("#doc-view [data-doc-key]");
  if (row && event.target === row && (event.key === "Enter" || event.key === " ")) {
    event.preventDefault();
    openDocumentDetails(row.dataset.docKey, row);
  }
});
documentsScreen.addEventListener("input", event => {
  const title = event.target.closest("[data-doc-upload-title]");
  if (title) docPendingUploads[Number(title.dataset.docUploadTitle)].title = title.value;
});
// "/" jumps to the search box (not while typing elsewhere).
document.addEventListener("keydown", event => {
  if (event.key !== "/" || documentsScreen.style.display !== "flex" || event.ctrlKey || event.metaKey || event.altKey) return;
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "") || document.activeElement?.isContentEditable) return;
  if ([docDrawer, docUploadDialog, docRenameDialog, docDeleteDialog].some(dialog => dialog.open)) return;
  event.preventDefault();
  documentsSearch.focus();
});
documentsSearch.addEventListener("input", renderDocumentList);
document.getElementById("doc-sort").addEventListener("change", event => { docState.sort = event.target.value; renderDocumentList(); });
document.getElementById("doc-upload-open").addEventListener("click", event => openDocumentUpload(event.currentTarget));
document.getElementById("doc-title-alert-btn").addEventListener("click", () => { docState.untitled = true; docState.category = "all"; renderDocuments(documentsCache); });
docFileInput.addEventListener("change", () => { docAddFiles(docFileInput.files); docFileInput.value = ""; });
const docDrop = document.getElementById("doc-drop");
["dragenter", "dragover"].forEach(type => docDrop.addEventListener(type, event => { event.preventDefault(); docDrop.classList.add("is-over"); }));
["dragleave", "drop"].forEach(type => docDrop.addEventListener(type, event => { event.preventDefault(); docDrop.classList.remove("is-over"); }));
docDrop.addEventListener("drop", event => { if (!docUploadBusy) docAddFiles(event.dataTransfer.files); });
docDrop.addEventListener("keydown", event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); docFileInput.click(); } });
docUploadAdd.addEventListener("click", addDocumentUploads);
document.getElementById("doc-rename-form").addEventListener("submit", saveDocumentRename);
document.getElementById("doc-delete-confirm").addEventListener("click", confirmDocumentDelete);
[docDrawer, docUploadDialog, docRenameDialog, docDeleteDialog].forEach(dialog => {
  // A click on the dimmed area outside closes it; Escape is the browser's.
  dialog.addEventListener("mousedown", event => { if (event.target === dialog && !docBusy && !docUploadBusy) dialog.close(); });
  dialog.addEventListener("cancel", event => { if (docBusy || docUploadBusy) event.preventDefault(); });
  dialog.addEventListener("close", () => {
    if (dialog === docDrawer) document.querySelectorAll("#doc-view .is-selected").forEach(row => row.classList.remove("is-selected"));
    setTimeout(docRestoreFocus, 0);
  });
});

// ==================== TECHNICAL REFERENCE ====================

let refActiveTab = "gallery";
let refDataLoaded = { gallery: false, safety: false, tools: false, specs: false };
let galleryCurrentCategory = null;
let galleryCurrentImages = [];
let lightboxIndex = -1;
let safetyDataCache = null;
let toolsDataCache = null;
let refActiveMedia = "images";
// Videos: the whole library is loaded once; folders, search and the tag
// filter work on it in the browser, so they answer instantly.
let referenceVideosCache = [];
let videoFoldersCache = [];
let videoTagsCache = [];
let videoFolder = null;            // open folder id, VL_NO_FOLDER, or null for the folder list
let videoLibraryLoaded = false;
const VL_NO_FOLDER = "__none";
const VL_VIDEO_TYPES = /\.(mp4|mov|avi|mkv|webm)$/i;
const VL_PICTURE_TYPES = /\.(jpe?g|png|webp)$/i;
let videoEditorTags = [];
let videoEditingVideo = null;      // the video being edited, or null when uploading
let videoEditorFile = null;        // chosen or dropped video file
let videoLibraryGeneration = 0;
let videoListRequest = 0;
let videoPlayerRequest = 0;
let videoEditorReturnFocus = null;
let videoPlayerReturnFocus = null;
let videoTagEditing = null;        // tag id being renamed in the tag manager
let videoTagConfirm = null;        // tag id waiting for "Confirm remove"
let vlPictureFiles = [];           // [{ file, name, url }] waiting in the picture upload window
let vlPicturesReturnFocus = null;
let galleryCategoriesCache = [];
let galleryCurrentLabelText = "";
let galleryVisibleCount = 60;      // pictures drawn at once; "Show more" adds the next batch
let lightboxLabel = "Pictures";
let lightboxReturnFocus = null;
const VL_ICONS = {
  image: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/></svg>',
  play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>',
  edit: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16zM13 7l4 4"/></svg>',
  tag: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12V4h8l10 10-8 8z"/><path d="M7.5 8h.01"/></svg>',
  folder: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
  x: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>',
};

// The server allows Administrators and Super Admins to change the library.
function canManageVideos() { return ["admin", "ship_superadmin", "superadmin"].includes(currentUser?.role); }

function resetVideoLibraryState() {
  videoLibraryGeneration++;
  videoListRequest++;
  referenceVideosCache = [];
  videoFoldersCache = [];
  videoTagsCache = [];
  videoFolder = null;
  videoLibraryLoaded = false;
  videoSearch.value = "";
  videoTagFilter.innerHTML = '<option value="">All tags</option>';
  referenceVideoGrid.replaceChildren();
  vlFolderGrid.replaceChildren();
  vlVideoCrumb.hidden = true;
  [referenceVideoUploadCard, videoPlayerDialog, videoTagsDialog, vlPicturesDialog].forEach(dialog => {
    delete dialog.dataset.busy;
    if (dialog.open) dialog.close();
  });
}

async function videoApi(path, options = {}) {
  const generation = videoLibraryGeneration;
  const response = await fetch(API_BASE + path, { ...options, headers: { ...authHeaders(), ...(options.headers || {}) } });
  if (generation !== videoLibraryGeneration) throw new Error("Library state changed.");
  if (handleUnauthorized(response)) throw new Error("Please sign in again.");
  const data = await response.json();
  if (!response.ok || data.success === false) throw new Error(data.detail || data.message || "The Video Library could not complete this request.");
  return data;
}

function videoTagMarkup(tags, limit = 3) {
  const visible = tags.slice(0, limit).map(tag => `<span class="video-tag-chip" title="${escapeHtml(tag.name)}">${escapeHtml(tag.name)}</span>`).join("");
  const rest = tags.slice(limit);
  return visible + (rest.length ? `<span class="video-tag-chip video-tag-more" title="${escapeHtml(rest.map(tag => tag.name).join(", "))}" aria-label="${escapeHtml(rest.map(tag => tag.name).join(", "))}">+${rest.length} more</span>` : "");
}

// ---- Related resources under an answer: only the sections the server found
// for what was asked, in the order it gives. Safety checks and tools render
// inside the answer card; pictures, videos and spares follow it.
const LIBRARY_PAGE_NAMES = { "visual-library": "Pictures & videos", "tools-library": "Tools & equipment", spares: "Spares", "safety-library": "Safety checks" };
const RESOURCE_ICONS = { part: '<path d="m12 3 8.5 4.5v9L12 21l-8.5-4.5v-9z"/><path d="M3.5 7.5 12 12l8.5-4.5M12 12v9"/>' };

function resourceHeading(title, viewAll, label) {
  const button = viewAll ? `<button type="button" class="wp-btn wp-btn--sm assistant-view-all">${escapeHtml(label || `View all in ${LIBRARY_PAGE_NAMES[viewAll.screen] || "the library"}`)}</button>` : "";
  return `<div class="related-videos-heading"><span>${escapeHtml(title)}</span><small>From your technical library</small>${button}</div>`;
}

function bindViewAll(section, viewAll) {
  section.querySelector(".assistant-view-all")?.addEventListener("click", () => openLibraryView(viewAll));
}

// Opens the library page a section came from, filtered to the same subject.
async function openLibraryView(viewAll = {}) {
  const query = String(viewAll.query || "");
  const typeInto = (input, value) => { if (!input) return; input.value = value; input.dispatchEvent(new Event("input", { bubbles: true })); };
  if (viewAll.screen === "spares") {
    showScreen("spares");
    await openSpares();
    typeInto(sparesSearch, query);
  } else if (viewAll.screen === "tools-library") {
    openLibrarySection("tools-library");
    typeInto(toolsSearch, query);
  } else if (viewAll.screen === "safety-library") {
    openLibrarySection("safety-library");
  } else {
    openLibrarySection("visual-library");
    if (viewAll.media === "videos") {
      document.querySelector('.ref-media-tab[data-media="videos"]')?.click();
      typeInto(document.getElementById("reference-video-search"), query);
    } else if (viewAll.category) {
      const label = galleryCategoriesCache.find(item => item.category === viewAll.category)?.label || viewAll.category.replace(/_images$/i, "").replace(/_/g, " ");
      await openGalleryCategory(viewAll.category, label);
    }
  }
}

function appendRelatedResources(message, result) {
  const resources = result.related_resources;
  // Answers saved before related resources existed carry only related_videos.
  if (!resources || !Array.isArray(resources.order)) {
    appendRelatedVideos(message, result.related_videos || []);
    return;
  }
  resources.order.forEach(name => {
    const section = resources.sections?.[name];
    if (!section?.items?.length) return;
    if (name === "pictures") appendRelatedPictures(message, section);
    else if (name === "videos") appendRelatedVideos(message, section.items, section);
    else if (name === "spares") appendRelatedSpares(message, section);
  });
}

// Pictures use the Visual Library tile: thumbnail, title, manual and page;
// a tile enlarges in the shared picture viewer.
function appendRelatedPictures(message, data) {
  const items = data.items.filter(item => item.url && item.thumbnail_url);
  if (!items.length) return;
  const section = document.createElement("section");
  section.className = "assistant-related-videos assistant-related-pictures";
  section.setAttribute("aria-label", "Related pictures");
  const exact = data.kind !== "subject_only";
  const total = data.total > items.length ? ` (${items.length} of ${data.total})` : "";
  section.innerHTML = `${resourceHeading((exact ? "Diagrams & pictures" : "Nearest pictures") + total, data.view_all, "Open in Visual Library")}<div class="vl-grid vl-grid--pictures"></div>`;
  const grid = section.querySelector(".vl-grid");
  const viewer = items.map(item => ({ name: item.name, url: item.url, imported: item.provenance?.source === "imported",
    provenance: { source_name: item.provenance?.ship_name || "", package_id: "" } }));
  items.forEach((item, index) => {
    const tile = document.createElement("button");
    tile.type = "button";
    tile.className = "vl-tile";
    tile.setAttribute("aria-label", `Enlarge picture: ${item.name}`);
    tile.innerHTML = `<span class="vl-ph is-loading"><span class="vl-image-fallback" aria-hidden="true">${VL_ICONS.image}</span><img data-lazy-src="${escapeHtml(API_BASE + item.thumbnail_url)}" alt="" loading="lazy"></span><span class="vl-tile-body"><span class="vl-tile-title-row"><b>${escapeHtml(item.name)}</b>${libraryBadge(item, "default")}</span><small>${escapeHtml(item.manual || "")}${item.page ? ` &middot; page ${escapeHtml(String(item.page))}` : ""}</small></span>`;
    tile.addEventListener("click", () => {
      galleryCurrentImages = viewer;
      openLightbox(index, "Pictures & diagrams", tile);
    });
    grid.appendChild(tile);
  });
  bindViewAll(section, data.view_all);
  message.appendChild(section);
  grid.querySelectorAll("img[data-lazy-src]").forEach(image => loadAuthenticatedLibraryImage(image));
}

// Spares show the catalogue part with its stock and the required quantity.
function appendRelatedSpares(message, data) {
  const section = document.createElement("section");
  section.className = "assistant-related-videos assistant-related-spares";
  section.setAttribute("aria-label", "Related spares");
  const stockTone = { in: "green", low: "amber", out: "red" };
  const stockLabel = { in: "In stock", low: "Low stock", out: "Out of stock" };
  section.innerHTML = `${resourceHeading("Spares", data.view_all)}<div class="work-answer-tools"><div class="assistant-tool-cards">${data.items.map(item => {
    const required = item.required !== undefined && item.required !== null && item.required !== "" ? `, ${item.required} required` : "";
    const details = [item.id, item.subsystem, `${item.on_hand ?? 0} in stock${required}`].filter(Boolean).join(" · ");
    // Text sits in the card's own <b>: a bare <span> here would take the legacy
    // ".work-answer-tools span" pill style.
    return `<button type="button" class="assistant-tool-card" data-spare="${escapeHtml(item.name || "")}" title="Open in Spares"><span class="assistant-tool-icon" aria-hidden="true"><svg viewBox="0 0 24 24">${RESOURCE_ICONS.part}</svg></span><b>${escapeHtml(item.name || "")}<br><small>${escapeHtml(details)}</small><br><span class="wp-chip wp-chip--${stockTone[item.status] || "grey"}">${stockLabel[item.status] || "Stock"}</span></b></button>`;
  }).join("")}</div></div>`;
  section.querySelectorAll("[data-spare]").forEach(button => button.addEventListener("click", () => openLibraryView({ screen: "spares", query: button.dataset.spare })));
  bindViewAll(section, data.view_all);
  message.appendChild(section);
}

function appendRelatedVideos(message, videos, data = null) {
  if (!videos.length) return;
  const section = document.createElement("section");
  section.className = "assistant-related-videos";
  section.setAttribute("aria-label", "Related videos");
  section.innerHTML = `${resourceHeading("Related videos", data?.view_all)}<div class="related-videos-list"></div>`;
  if (data?.view_all) bindViewAll(section, data.view_all);
  const list = section.querySelector(".related-videos-list");
  videos.slice(0, 3).forEach(video => {
    if (!/^[a-zA-Z0-9-]+$/.test(video.id || "")) return;
    const card = document.createElement("article");
    card.className = "assistant-video-card";
    card.innerHTML = `<img src="${API_BASE}/reference/gallery/videos/${encodeURIComponent(video.id)}/thumbnail" alt="" loading="lazy"><div class="assistant-video-info"><strong>${escapeHtml(video.name)}</strong><div class="video-selected-tags">${videoTagMarkup(video.tags || [], 2)}</div></div><button type="button" class="video-watch-button" aria-label="Watch ${escapeHtml(video.name)}">▶ Watch</button>`;
    card.querySelector("button").addEventListener("click", event => openReferenceVideoPlayer(video.id, event.currentTarget));
    list.appendChild(card);
  });
  if (list.children.length) message.appendChild(section);
}

async function openReferenceVideoPlayer(videoId, trigger) {
  const request = ++videoPlayerRequest;
  const generation = videoLibraryGeneration;
  videoPlayerReturnFocus = trigger;
  videoPlayerMedia.pause();
  videoPlayerMedia.removeAttribute("src");
  videoPlayerMedia.hidden = true;
  document.getElementById("reference-video-player-title").textContent = "Watch video";
  document.getElementById("reference-video-player-status").textContent = "Loading video…";
  document.getElementById("reference-video-player-description").textContent = "";
  document.getElementById("reference-video-player-tags").replaceChildren();
  if (!videoPlayerDialog.open) videoPlayerDialog.showModal();
  try {
    const importedVideo = referenceVideosCache.find(item => item.id === videoId && item.imported);
    const { video } = importedVideo ? { video: importedVideo } : await videoApi("/reference/gallery/videos/" + encodeURIComponent(videoId));
    if (importedVideo) await importedAssetReady(video);
    if (request !== videoPlayerRequest || generation !== videoLibraryGeneration || !videoPlayerDialog.open) return;
    if (!video.imported && !video.url?.startsWith("/static/procedure-videos/")) throw new Error("This video is unavailable.");
    document.getElementById("reference-video-player-title").textContent = video.name;
    document.getElementById("reference-video-player-description").textContent = video.imported ? "Read-only reference · Source " + video.provenance.source_ship_id + " · Package " + video.provenance.package_id : video.description || "";
    document.getElementById("reference-video-player-tags").innerHTML = importedBadge(video) + videoTagMarkup(video.tags || [], 20);
    document.getElementById("reference-video-player-status").textContent = "";
    videoPlayerMedia.src = video.imported ? video.url : API_BASE + video.url;
    if (video.imported) videoPlayerMedia.removeAttribute("poster");
    else videoPlayerMedia.poster = API_BASE + `/reference/gallery/videos/${encodeURIComponent(video.id)}/thumbnail`;
    videoPlayerMedia.hidden = false;
    videoPlayerMedia.load();
    const playback = videoPlayerMedia.play();
    playback?.catch(() => {}); // Native controls remain available if autoplay is restricted.
  } catch (error) {
    if (request === videoPlayerRequest && generation === videoLibraryGeneration) document.getElementById("reference-video-player-status").textContent = error.message;
  }
}

document.getElementById("reference-video-player-close").addEventListener("click", () => videoPlayerDialog.close());
videoPlayerDialog.addEventListener("close", () => {
  videoPlayerRequest++;
  videoPlayerMedia.pause();
  videoPlayerMedia.removeAttribute("src");
  videoPlayerMedia.removeAttribute("poster");
  videoPlayerMedia.load();
  if (videoPlayerReturnFocus?.isConnected) videoPlayerReturnFocus.focus();
});
videoPlayerMedia.addEventListener("error", () => { if (videoPlayerDialog.open) document.getElementById("reference-video-player-status").textContent = "This video format could not be played by your browser."; });
// Shared dialog behaviour: a click on the dimmed backdrop closes the window,
// and neither Escape nor the backdrop closes it while it is saving.
[referenceVideoUploadCard, videoPlayerDialog, videoTagsDialog, vlPicturesDialog].forEach(dialog => {
  dialog.addEventListener("mousedown", event => {
    if (event.target === dialog && !dialog.dataset.busy) dialog.close();
  });
  dialog.addEventListener("cancel", event => { if (dialog.dataset.busy) event.preventDefault(); });
});

function vlSetBusy(dialog, busy) {
  if (busy) dialog.dataset.busy = "true";
  else delete dialog.dataset.busy;
}

// -------- Upload / edit a video --------

function vlFolderName(id) {
  if (id === VL_NO_FOLDER) return "Not in a folder";
  return videoFoldersCache.find(folder => folder.id === id)?.name || "";
}

function vlVideoFolderId(video) { return video.folder_id || VL_NO_FOLDER; }

function renderVideoFolderSelect(selected) {
  const noFolder = selected === "" ? '<option value="">Not in a folder</option>' : "";
  videoFolderSelect.innerHTML = noFolder
    + videoFoldersCache.filter(folder => !folder.imported).map(folder => `<option value="${escapeHtml(folder.id)}">${escapeHtml(folder.name)}</option>`).join("")
    + '<option value="__new">New folder…</option>';
  // "" (not in a folder) is a real choice when editing; otherwise fall back to the first folder.
  const wanted = selected ?? (videoFoldersCache.find(folder => !folder.imported)?.id || "__new");
  videoFolderSelect.value = [...videoFolderSelect.options].some(option => option.value === wanted) ? wanted : (videoFoldersCache.find(folder => !folder.imported)?.id || "__new");
  videoFolderNew.value = "";
  videoFolderNew.hidden = videoFolderSelect.value !== "__new";
}
videoFolderSelect.addEventListener("change", () => {
  videoFolderNew.hidden = videoFolderSelect.value !== "__new";
  if (!videoFolderNew.hidden) videoFolderNew.focus();
});

function renderVideoEditorTags() {
  videoTagChips.innerHTML = videoEditorTags.map((name, index) => `<span class="vl-chip">${escapeHtml(name)}<button type="button" data-tag-index="${index}" aria-label="Remove ${escapeHtml(name)}">×</button></span>`).join("");
  videoTagInput.placeholder = videoEditorTags.length >= 20 ? "20 tags chosen" : "Search or add a topic…";
  renderVideoTagSuggestions();
}

// Existing tags not yet chosen, as "+ tag" buttons; typing narrows them.
function renderVideoTagSuggestions() {
  const needle = videoTagInput.value.trim().toLocaleLowerCase();
  const chosen = new Set(videoEditorTags.map(name => name.toLocaleLowerCase()));
  const matches = videoTagsCache.filter(tag => !chosen.has(tag.name.toLocaleLowerCase()) && (!needle || tag.name.toLocaleLowerCase().includes(needle))).slice(0, 8);
  videoTagSuggestions.innerHTML = matches.map(tag => `<button type="button" class="vl-chip vl-chip--add" data-tag-name="${escapeHtml(tag.name)}" aria-label="Add tag ${escapeHtml(tag.name)}">+ ${escapeHtml(tag.name)}</button>`).join("");
}

function videoEditorError(text, field) {
  referenceVideoUploadMessage.className = "vl-message error";
  referenceVideoUploadMessage.textContent = text;
  field?.focus();
  return false;
}

function addVideoEditorTag(rawName) {
  const name = String(rawName || "").replace(/,/g, " ").trim().replace(/\s+/g, " ");
  if (!name) return true;
  if (name.length > 60) return videoEditorError("Tags can contain up to 60 characters.", videoTagInput);
  if (videoEditorTags.some(tag => tag.toLocaleLowerCase() === name.toLocaleLowerCase())) { videoTagInput.value = ""; renderVideoTagSuggestions(); return true; }
  if (videoEditorTags.length >= 20) return videoEditorError("Choose at most 20 tags.", videoTagInput);
  // Reuse the library's spelling of an existing tag.
  videoEditorTags.push(videoTagsCache.find(tag => tag.name.toLocaleLowerCase() === name.toLocaleLowerCase())?.name || name);
  videoTagInput.value = "";
  referenceVideoUploadMessage.textContent = "";
  renderVideoEditorTags();
  return true;
}

videoTagInput.addEventListener("input", renderVideoTagSuggestions);
videoTagInput.addEventListener("keydown", event => {
  if (event.key === "Enter" || event.key === ",") {
    event.preventDefault();
    addVideoEditorTag(videoTagInput.value);
  } else if (event.key === "Backspace" && !videoTagInput.value && videoEditorTags.length) {
    videoEditorTags.pop();
    renderVideoEditorTags();
  }
});
document.getElementById("reference-video-tag-box").addEventListener("click", event => {
  const remove = event.target.closest("[data-tag-index]");
  if (remove) {
    videoEditorTags.splice(Number(remove.dataset.tagIndex), 1);
    renderVideoEditorTags();
  }
  videoTagInput.focus();
});
videoTagSuggestions.addEventListener("click", event => {
  const button = event.target.closest("[data-tag-name]");
  if (!button) return;
  addVideoEditorTag(button.dataset.tagName);
  videoTagInput.focus();
});

function openReferenceVideoUpload(video = null, trigger = null) {
  if (!canManageVideos() || video?.imported || videoFoldersCache.find(folder => folder.id === videoFolder)?.imported) return;
  videoEditingVideo = video;
  videoEditorFile = null;
  videoEditorReturnFocus = trigger || document.activeElement;
  referenceVideoUploadName.value = video?.name || "";
  videoDescription.value = video?.description || "";
  videoEditorTags = (video?.tags || []).map(tag => tag.name);
  videoTagInput.value = "";
  document.getElementById("reference-video-upload-title").textContent = video ? "Edit video" : "Upload a video";
  referenceVideoUploadBtn.textContent = video ? "Save changes" : "Upload video";
  referenceVideoUploadBtn.disabled = false;
  referenceVideoUploadCancelBtn.disabled = false;
  referenceVideoUploadFile.value = "";
  referenceVideoUploadFileName.textContent = video ? "Replace the video file (optional)" : "Choose a video file";
  referenceVideoUploadMessage.textContent = "";
  referenceVideoUploadMessage.className = "vl-message";
  // A new video goes in the open folder; an edited one starts in its own folder.
  renderVideoFolderSelect(video ? (video.folder_id || "") : (videoFolder && videoFolder !== VL_NO_FOLDER ? videoFolder : undefined));
  renderVideoEditorTags();
  vlSetBusy(referenceVideoUploadCard, false);
  referenceVideoUploadCard.showModal();
  referenceVideoUploadName.focus();
}

function closeReferenceVideoUpload() {
  if (referenceVideoUploadCard.open) referenceVideoUploadCard.close();
}
referenceVideoUploadCard.addEventListener("close", () => {
  videoEditingVideo = null;
  videoEditorFile = null;
  if (videoEditorReturnFocus?.isConnected) videoEditorReturnFocus.focus();
  videoEditorReturnFocus = null;
});

function chooseVideoEditorFile(file) {
  if (!file) return;
  if (!VL_VIDEO_TYPES.test(file.name)) {
    videoEditorError("Choose an MP4, MOV, AVI, MKV or WebM video file.");
    return;
  }
  videoEditorFile = file;
  referenceVideoUploadFileName.textContent = file.name;
  referenceVideoUploadMessage.textContent = "";
  if (!referenceVideoUploadName.value.trim()) referenceVideoUploadName.value = file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim();
}

referenceVideoUploadOpenBtn.addEventListener("click", event => openReferenceVideoUpload(null, event.currentTarget));
vlVideoAddHere.addEventListener("click", event => openReferenceVideoUpload(null, event.currentTarget));
referenceVideoUploadCancelBtn.addEventListener("click", () => { if (!referenceVideoUploadCard.dataset.busy) closeReferenceVideoUpload(); });
referenceVideoUploadCard.querySelector("[data-reference-video-upload-close]").addEventListener("click", () => { if (!referenceVideoUploadCard.dataset.busy) closeReferenceVideoUpload(); });
referenceVideoUploadFile.addEventListener("change", () => chooseVideoEditorFile(referenceVideoUploadFile.files[0]));
vlDropZone(document.getElementById("reference-video-drop"), files => chooseVideoEditorFile(files[0]));

// Drag-and-drop onto an upload area (the file input still works by click or keyboard).
function vlDropZone(zone, onFiles) {
  ["dragenter", "dragover"].forEach(type => zone.addEventListener(type, event => { event.preventDefault(); zone.classList.add("is-over"); }));
  ["dragleave", "drop"].forEach(type => zone.addEventListener(type, event => { event.preventDefault(); zone.classList.remove("is-over"); }));
  zone.addEventListener("drop", event => { if (event.dataTransfer?.files?.length) onFiles([...event.dataTransfer.files]); });
}

referenceVideoUploadBtn.addEventListener("click", async () => {
  if (!canManageVideos() || referenceVideoUploadCard.dataset.busy) return;
  const editing = videoEditingVideo;
  const name = referenceVideoUploadName.value.trim();
  if (!name) return videoEditorError("Enter a video name.", referenceVideoUploadName);
  if (!editing && !videoEditorFile) return videoEditorError("Choose a video file to upload.", referenceVideoUploadFile);
  let folderName = "";
  if (videoFolderSelect.value === "__new") {
    folderName = videoFolderNew.value.trim().replace(/\s+/g, " ");
    if (!folderName) return videoEditorError("Enter a name for the new folder.", videoFolderNew);
  } else {
    folderName = vlFolderName(videoFolderSelect.value);
  }
  if (videoTagInput.value.trim() && !addVideoEditorTag(videoTagInput.value)) return;

  const generation = videoLibraryGeneration;
  const idleLabel = referenceVideoUploadBtn.textContent;
  vlSetBusy(referenceVideoUploadCard, true);
  referenceVideoUploadBtn.disabled = true;
  referenceVideoUploadCancelBtn.disabled = true;
  referenceVideoUploadBtn.textContent = editing ? "Saving…" : "Uploading…";
  referenceVideoUploadMessage.className = "vl-message";
  referenceVideoUploadMessage.textContent = editing ? "" : "Uploading the video. Keep this window open.";
  let toast = "";
  let openFolderName = null;
  try {
    if (editing) {
      let { video } = await videoApi("/reference/gallery/videos/" + encodeURIComponent(editing.id), {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, description: videoDescription.value.trim(), tags: videoEditorTags, folder: folderName }),
      });
      if (videoEditorFile) {
        referenceVideoUploadMessage.textContent = "Replacing the video file. Keep this window open.";
        const form = new FormData();
        form.append("video_file", videoEditorFile);
        ({ video } = await videoApi(`/reference/gallery/videos/${encodeURIComponent(video.id)}/file`, { method: "POST", body: form }));
      }
      const moved = (editing.folder_id || "") !== (video.folder_id || "");
      toast = moved ? `Video moved to ${video.folder || "no folder"}` : (videoEditorFile ? "Video updated with the new file" : "Video updated");
    } else {
      const form = new FormData();
      form.append("display_name", name);
      form.append("description", videoDescription.value.trim());
      form.append("tags", JSON.stringify(videoEditorTags));
      form.append("folder", folderName);
      form.append("video_file", videoEditorFile);
      await videoApi("/reference/gallery/videos/upload", { method: "POST", body: form });
      toast = folderName ? `Video added to ${folderName}` : `Video added: ${name}`;
      openFolderName = folderName;
    }
    if (generation !== videoLibraryGeneration) return;
    vlSetBusy(referenceVideoUploadCard, false);
    closeReferenceVideoUpload();
    showPageToast(toast);
    await loadReferenceVideos();
    if (openFolderName !== null) {
      // Show the folder the new video went into, as the upload window promised.
      const folder = videoFoldersCache.find(item => item.name.toLocaleLowerCase() === openFolderName.toLocaleLowerCase());
      openVideoFolder(folder ? folder.id : VL_NO_FOLDER, false);
    }
  } catch (err) {
    if (generation !== videoLibraryGeneration) return;
    videoEditorError(err.message);
    if (editing) void loadReferenceVideos(); // the details may have saved before the file failed
  } finally {
    if (generation === videoLibraryGeneration) {
      vlSetBusy(referenceVideoUploadCard, false);
      referenceVideoUploadBtn.disabled = false;
      referenceVideoUploadCancelBtn.disabled = false;
      referenceVideoUploadBtn.textContent = idleLabel;
    }
  }
});

// -------- Tag manager --------

function renderVideoTagManager() {
  const needle = document.getElementById("video-tags-search").value.trim().toLocaleLowerCase();
  const list = document.getElementById("video-tags-list");
  const tags = videoTagsCache.filter(tag => tag.name.toLocaleLowerCase().includes(needle));
  list.innerHTML = tags.map(tag => {
    const count = Number(tag.video_count) || 0;
    const name = escapeHtml(tag.name);
    const editing = videoTagEditing === tag.id;
    const confirming = videoTagConfirm === tag.id;
    return `<div class="vl-tag-row" data-tag-id="${escapeHtml(tag.id)}">
      ${editing ? `<input class="vl-field" id="video-tag-rename" value="${name}" maxlength="60" aria-label="New name for ${name}" autocomplete="off">` : `<span class="vl-tag-name">${name}</span>`}
      <span class="vl-tag-count">${count} ${count === 1 ? "video" : "videos"}</span>
      ${editing
        ? '<button type="button" class="vl-btn vl-btn--primary vl-btn--sm" data-tag-save>Save</button><button type="button" class="vl-btn vl-btn--sm" data-tag-cancel>Cancel</button>'
        : `<button type="button" class="vl-btn vl-btn--sm" data-tag-rename aria-label="Rename ${name}">Rename</button><button type="button" class="vl-btn vl-btn--sm vl-btn--danger${confirming ? " is-confirm" : ""}" data-tag-remove aria-label="${confirming ? "Confirm remove" : "Remove"} ${name}">${confirming ? "Confirm remove" : "Remove"}</button>`}
    </div>`;
  }).join("") || '<div class="vl-empty vl-empty--small"><b>No tags found</b>Create a new tag above.</div>';
  const input = document.getElementById("video-tag-rename");
  if (input) { input.focus(); input.select(); }
}

function videoTagStatus(text, error = false) {
  const status = document.getElementById("video-tags-status");
  status.textContent = text;
  status.classList.toggle("is-error", error);
}

async function videoTagManagerAction(action, done) {
  if (!canManageVideos() || videoTagsDialog.dataset.busy) return;
  const generation = videoLibraryGeneration;
  vlSetBusy(videoTagsDialog, true);
  videoTagsDialog.querySelectorAll("button, input").forEach(control => { if (control.id !== "video-tags-search") control.disabled = true; });
  try {
    const result = await action();
    if (generation !== videoLibraryGeneration) return;
    videoTagEditing = null;
    videoTagConfirm = null;
    await loadReferenceVideos();
    videoTagStatus(done(result));
  } catch (error) {
    if (generation === videoLibraryGeneration) videoTagStatus(error.message, true);
  } finally {
    if (generation === videoLibraryGeneration) {
      vlSetBusy(videoTagsDialog, false);
      videoTagsDialog.querySelectorAll("button, input").forEach(control => { control.disabled = false; });
      renderVideoTagManager();
    }
  }
}

function saveVideoTagRename() {
  const tag = videoTagsCache.find(item => item.id === videoTagEditing);
  const name = document.getElementById("video-tag-rename")?.value.trim().replace(/\s+/g, " ");
  if (!tag) return;
  if (!name) { videoTagStatus("Enter a tag name.", true); return; }
  if (name === tag.name) { videoTagEditing = null; renderVideoTagManager(); return; }
  videoTagManagerAction(() => videoApi("/reference/gallery/video-tags/" + encodeURIComponent(tag.id), {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }),
  }), () => `Tag renamed to ${name}`);
}

document.getElementById("video-tags-list").addEventListener("click", event => {
  const button = event.target.closest("button");
  const row = event.target.closest("[data-tag-id]");
  if (!button || !row) return;
  const tag = videoTagsCache.find(item => item.id === row.dataset.tagId);
  if (!tag) return;
  if (button.hasAttribute("data-tag-rename")) {
    videoTagEditing = tag.id; videoTagConfirm = null; videoTagStatus("");
    renderVideoTagManager();
  } else if (button.hasAttribute("data-tag-cancel")) {
    videoTagEditing = null;
    renderVideoTagManager();
    row.ownerDocument.querySelector(`[data-tag-id="${CSS.escape(tag.id)}"] [data-tag-rename]`)?.focus();
  } else if (button.hasAttribute("data-tag-save")) {
    saveVideoTagRename();
  } else if (button.hasAttribute("data-tag-remove")) {
    if (videoTagConfirm !== tag.id) {
      // First press asks; the second press removes the tag from every video.
      videoTagConfirm = tag.id; videoTagEditing = null;
      const count = Number(tag.video_count) || 0;
      videoTagStatus(count ? `“${tag.name}” will be taken off ${count} ${count === 1 ? "video" : "videos"}. Select Confirm remove to continue.` : `Select Confirm remove to delete “${tag.name}”.`);
      renderVideoTagManager();
      document.querySelector(`#video-tags-list [data-tag-id="${CSS.escape(tag.id)}"] [data-tag-remove]`)?.focus();
      return;
    }
    videoTagManagerAction(() => videoApi(`/reference/gallery/video-tags/${encodeURIComponent(tag.id)}?force=true`, { method: "DELETE" }), () => "Tag removed");
  }
});
document.getElementById("video-tags-list").addEventListener("keydown", event => {
  if (event.target.id !== "video-tag-rename") return;
  if (event.key === "Enter") { event.preventDefault(); saveVideoTagRename(); }
  if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); videoTagEditing = null; renderVideoTagManager(); }
});
// Escape while renaming cancels the rename, not the whole window.
videoTagsDialog.addEventListener("cancel", event => {
  if (videoTagEditing || videoTagConfirm) { event.preventDefault(); videoTagEditing = null; videoTagConfirm = null; videoTagStatus(""); renderVideoTagManager(); }
});

videoTagsManage.addEventListener("click", async () => {
  if (!canManageVideos()) return;
  videoTagEditing = null;
  videoTagConfirm = null;
  document.getElementById("video-tags-search").value = "";
  document.getElementById("video-tag-create-name").value = "";
  videoTagStatus("");
  renderVideoTagManager();
  videoTagsDialog.showModal();
  document.getElementById("video-tag-create-name").focus();
  const generation = videoLibraryGeneration;
  try {
    const data = await videoApi("/reference/gallery/video-tags");
    if (generation !== videoLibraryGeneration) return;
    videoTagsCache = data.tags || [];
    renderVideoTagManager();
  } catch (error) { if (generation === videoLibraryGeneration) videoTagStatus(error.message, true); }
});
document.getElementById("video-tags-close").addEventListener("click", () => { if (!videoTagsDialog.dataset.busy) videoTagsDialog.close(); });
document.getElementById("video-tags-done").addEventListener("click", () => { if (!videoTagsDialog.dataset.busy) videoTagsDialog.close(); });
videoTagsDialog.addEventListener("close", () => { if (!videoTagsManage.hidden) videoTagsManage.focus(); });
document.getElementById("video-tags-search").addEventListener("input", renderVideoTagManager);
document.getElementById("video-tag-create-form").addEventListener("submit", event => {
  event.preventDefault();
  const name = document.getElementById("video-tag-create-name").value.trim().replace(/\s+/g, " ");
  if (!name) return;
  if (videoTagsCache.some(tag => tag.name.toLocaleLowerCase() === name.toLocaleLowerCase())) {
    videoTagStatus("That tag already exists.", true);
    return;
  }
  videoTagManagerAction(() => videoApi("/reference/gallery/video-tags", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }),
  }), () => {
    document.getElementById("video-tag-create-name").value = "";
    return `Tag added: ${name}`;
  });
});

// -------- Upload pictures --------

function openPictureUpload(category = null, trigger = null) {
  if (!canManageVideos() || galleryCategoriesCache.find(item => item.category === category)?.imported) return;
  vlPicturesReturnFocus = trigger || document.activeElement;
  vlPicturesCategory.innerHTML = galleryCategoriesCache.filter(item => !item.imported).map(item => `<option value="${escapeHtml(item.category)}">${escapeHtml(item.label)}</option>`).join("")
    + '<option value="__new">New manual or topic…</option>';
  vlPicturesCategory.value = category || galleryCategoriesCache.find(item => !item.imported)?.category || "__new";
  vlPicturesNew.value = "";
  vlPicturesNew.hidden = vlPicturesCategory.value !== "__new";
  vlPicturesFile.value = "";
  vlClearPictureFiles();
  vlPictureMessage("");
  renderPictureUploadList();
  vlSetBusy(vlPicturesDialog, false);
  vlPicturesDialog.showModal();
  vlPicturesCategory.focus();
}

function vlClearPictureFiles() {
  vlPictureFiles.forEach(item => URL.revokeObjectURL(item.url));
  vlPictureFiles = [];
}

function vlPictureMessage(text, error = true) {
  vlPicturesMessage.className = "vl-message" + (error && text ? " error" : "");
  vlPicturesMessage.textContent = text;
}

function addPictureFiles(files) {
  const pictures = [...files].filter(file => VL_PICTURE_TYPES.test(file.name) || ["image/jpeg", "image/png", "image/webp"].includes(file.type));
  const room = 20 - vlPictureFiles.length;
  pictures.slice(0, Math.max(0, room)).forEach(file => vlPictureFiles.push({
    file, url: URL.createObjectURL(file),
    name: file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim(),
  }));
  const notes = [];
  if (pictures.length < files.length) notes.push("Only JPG, PNG or WebP pictures can be added.");
  if (pictures.length > room) notes.push(`Up to 20 pictures at a time. ${Math.max(0, room)} ${room === 1 ? "was" : "were"} added.`);
  vlPictureMessage(notes.join(" "));
  renderPictureUploadList();
}

function renderPictureUploadList() {
  vlPicturesList.innerHTML = vlPictureFiles.map((item, index) => `<div class="vl-upload-row">
      <span class="vl-upload-thumb"><img src="${item.url}" alt=""></span>
      <input class="vl-field" data-picture-index="${index}" value="${escapeHtml(item.name)}" maxlength="150" aria-label="Name of picture ${index + 1}" placeholder="Picture name" autocomplete="off">
      <button type="button" class="vl-x" data-picture-remove="${index}" aria-label="Remove ${escapeHtml(item.name || "picture " + (index + 1))}">${VL_ICONS.x}</button>
    </div>`).join("");
  const count = vlPictureFiles.length;
  vlPicturesSubmit.disabled = !count;
  vlPicturesSubmit.textContent = count > 1 ? `Add ${count} pictures` : (count ? "Add picture" : "Add pictures");
}

vlPicturesCategory.addEventListener("change", () => {
  vlPicturesNew.hidden = vlPicturesCategory.value !== "__new";
  if (!vlPicturesNew.hidden) vlPicturesNew.focus();
});
vlPicturesFile.addEventListener("change", () => { addPictureFiles(vlPicturesFile.files); vlPicturesFile.value = ""; });
vlDropZone(document.getElementById("vl-pictures-drop"), addPictureFiles);
vlPicturesList.addEventListener("input", event => {
  const index = event.target.dataset.pictureIndex;
  if (index !== undefined && vlPictureFiles[index]) vlPictureFiles[index].name = event.target.value;
});
vlPicturesList.addEventListener("click", event => {
  const button = event.target.closest("[data-picture-remove]");
  if (!button || vlPicturesDialog.dataset.busy) return;
  const index = Number(button.dataset.pictureRemove);
  URL.revokeObjectURL(vlPictureFiles[index].url);
  vlPictureFiles.splice(index, 1);
  renderPictureUploadList();
  (vlPicturesList.querySelectorAll("[data-picture-remove]")[Math.min(index, vlPictureFiles.length - 1)] || vlPicturesFile).focus();
});
vlPicturesDialog.querySelector("[data-vl-pictures-close]").addEventListener("click", () => { if (!vlPicturesDialog.dataset.busy) vlPicturesDialog.close(); });
document.getElementById("vl-pictures-cancel").addEventListener("click", () => { if (!vlPicturesDialog.dataset.busy) vlPicturesDialog.close(); });
vlPicturesDialog.addEventListener("close", () => {
  vlClearPictureFiles();
  vlPicturesList.replaceChildren();
  if (vlPicturesReturnFocus?.isConnected) vlPicturesReturnFocus.focus();
  vlPicturesReturnFocus = null;
});
vlPicturesUploadOpen.addEventListener("click", event => openPictureUpload(null, event.currentTarget));
galleryAddHere.addEventListener("click", event => openPictureUpload(galleryCurrentCategory, event.currentTarget));

vlPicturesSubmit.addEventListener("click", async () => {
  if (!canManageVideos() || vlPicturesDialog.dataset.busy || !vlPictureFiles.length) return;
  const isNew = vlPicturesCategory.value === "__new";
  const newLabel = vlPicturesNew.value.trim().replace(/\s+/g, " ");
  if (isNew && !newLabel) { vlPictureMessage("Enter a name for the new manual or topic."); vlPicturesNew.focus(); return; }
  const form = new FormData();
  vlPictureFiles.forEach(item => form.append("files", item.file));
  form.append("names", JSON.stringify(vlPictureFiles.map(item => item.name.trim())));
  form.append(isNew ? "new_category" : "category", isNew ? newLabel : vlPicturesCategory.value);
  const generation = videoLibraryGeneration;
  const idleLabel = vlPicturesSubmit.textContent;
  vlSetBusy(vlPicturesDialog, true);
  vlPicturesDialog.querySelectorAll("button, input, select").forEach(control => { control.disabled = true; });
  vlPicturesSubmit.textContent = "Adding…";
  vlPictureMessage("");
  try {
    const data = await videoApi("/reference/gallery/images/upload", { method: "POST", body: form });
    if (generation !== videoLibraryGeneration) return;
    vlSetBusy(vlPicturesDialog, false);
    vlPicturesDialog.close();
    showPageToast(data.message);
    await loadGalleryCategories();
    refActiveMedia = "images";
    switchRefMedia("images");
    await openGalleryCategory(data.category, data.label);
  } catch (err) {
    if (generation === videoLibraryGeneration) vlPictureMessage(err.message);
  } finally {
    if (generation === videoLibraryGeneration) {
      vlSetBusy(vlPicturesDialog, false);
      vlPicturesDialog.querySelectorAll("button, input, select").forEach(control => { control.disabled = false; });
      if (vlPicturesDialog.open) { vlPicturesSubmit.textContent = idleLabel; renderPictureUploadList(); }
    }
  }
});

function openReference() {
  // The library is a simple starting point. Content is loaded only after a
  // technician chooses the task they need, rather than opening four dense
  // reference panels at once.
}

const librarySectionLoaders = {
  "visual-library": () => {
    if (!refDataLoaded.gallery) { loadGalleryCategories(); refDataLoaded.gallery = true; }
    switchRefMedia(refActiveMedia); // current person's buttons; the Videos tab loads its library
    if (refActiveMedia === "images") void loadReferenceVideos(); // for the Videos count
  },
  "safety-library": () => {
    if (!refDataLoaded.safety) { loadSafety(); refDataLoaded.safety = true; }
  },
  "tools-library": () => {
    if (!refDataLoaded.tools) { loadTools(); refDataLoaded.tools = true; }
  },
};

function openLibrarySection(screen) {
  // System Details now lives in the Radar System Map so the same equipment
  // story is not presented in two different places. Keep this redirect for
  // saved links or any older button that still refers to the old route.
  if (screen === "system-library") {
    showScreen("subsystem");
    openSubsystemWalkthrough();
    return;
  }
  showScreen(screen);
  librarySectionLoaders[screen]?.();
}

function switchRefTab(tab) {
  refActiveTab = tab;
  refTabs.forEach(btn => btn.classList.toggle("active", btn.dataset.tab === tab));
  Object.entries(refPanes).forEach(([name, el]) => el.classList.toggle("active", name === tab));

  if (tab === "gallery" && !refDataLoaded.gallery) { loadGalleryCategories(); refDataLoaded.gallery = true; }
  if (tab === "safety" && !refDataLoaded.safety) { loadSafety(); refDataLoaded.safety = true; }
  if (tab === "tools" && !refDataLoaded.tools) { loadTools(); refDataLoaded.tools = true; }
  if (tab === "specs" && !refDataLoaded.specs) { loadSpecs(); refDataLoaded.specs = true; }
}

refTabs.forEach(btn => btn.addEventListener("click", () => switchRefTab(btn.dataset.tab)));

function switchRefMedia(media) {
  refActiveMedia = media;
  refMediaTabs.forEach(button => {
    button.classList.toggle("active", button.dataset.media === media);
    button.setAttribute("aria-selected", String(button.dataset.media === media));
  });
  const showImages = media === "images";
  galleryCategoriesView.style.display = showImages && !galleryCurrentCategory ? "block" : "none";
  galleryImagesView.style.display = showImages && galleryCurrentCategory ? "block" : "none";
  referenceVideosView.style.display = showImages ? "none" : "block";
  updateVisualLibraryActions();
  if (!showImages) {
    if (videoLibraryLoaded) renderVideoLibrary();
    void loadReferenceVideos();
  }
}

// Upload, "Add … here" and tag management are for administrators, and each
// shows where the mockup puts it.
function updateVisualLibraryActions() {
  const admin = canManageVideos();
  const images = refActiveMedia === "images";
  const importedPictures = galleryCategoriesCache.find(item => item.category === galleryCurrentCategory)?.imported;
  const importedVideos = videoFoldersCache.find(item => item.id === videoFolder)?.imported;
  vlPicturesUploadOpen.hidden = !admin || !images || Boolean(galleryCurrentCategory);
  galleryAddHere.hidden = !admin || importedPictures;
  videoTagsManage.hidden = !admin || images;
  referenceVideoUploadOpenBtn.hidden = !admin || images || videoFolder !== null;
  vlVideoAddHere.hidden = !admin || importedVideos || videoFolder === null || videoFolder === VL_NO_FOLDER;
}

// A tab press starts that tab from its top level, as in the mockup.
refMediaTabs.forEach(button => button.addEventListener("click", () => {
  if (button.dataset.media === refActiveMedia) return;
  if (button.dataset.media === "images") {
    galleryCurrentCategory = null;
    document.getElementById("gallery-manual-search").value = "";
    renderGalleryCategories();
  } else {
    videoFolder = null;
    videoSearch.value = "";
    videoTagFilter.value = "";
  }
  switchRefMedia(button.dataset.media);
}));

// "/" jumps to the search box of the view on screen.
document.addEventListener("keydown", event => {
  if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
  if (!document.getElementById("visual-library-screen").getClientRects().length) return; // page not on screen
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName) || document.querySelector("dialog[open]") || lightboxOverlay.style.display === "flex") return;
  const search = refActiveMedia === "videos" ? videoSearch : (galleryCurrentCategory ? gallerySearch : document.getElementById("gallery-manual-search"));
  event.preventDefault();
  search.focus();
});

async function loadReferenceVideos() {
  const request = ++videoListRequest;
  if (!videoLibraryLoaded) {
    referenceVideoGrid.replaceChildren();
    vlFolderGrid.innerHTML = '<div class="vl-empty">Loading training videos…</div>';
  }
  try {
    const [videos, folders, tags] = await Promise.all([
      videoApi("/reference/gallery/videos"), videoApi("/reference/gallery/video-folders"), videoApi("/reference/gallery/video-tags"),
    ]);
    if (!videoLibraryLoaded && request === videoListRequest && currentUser) {
      referenceVideosCache = videos.videos || []; videoFoldersCache = folders.folders || []; videoTagsCache = tags.tags || [];
      renderVideoLibrary();
    }
    const imported = await getImportedPresentation(["videos"]);
    if (request !== videoListRequest || !currentUser) return;
    referenceVideosCache = [...(videos.videos || []), ...imported.videos];
    const sourceFolders = [...new Map(imported.videos.map(video => [video.folder_id, { id: video.folder_id, name: video.provenance.source_name, imported: true, provenance: video.provenance }])).values()];
    videoFoldersCache = [...(folders.folders || []), ...sourceFolders];
    if (imported.error) showPageToast(imported.error);
    videoTagsCache = tags.tags || [];
    videoLibraryLoaded = true;
    if (videoFolder && videoFolder !== VL_NO_FOLDER && !videoFoldersCache.some(folder => folder.id === videoFolder)) videoFolder = null;
    document.getElementById("vl-count-videos").textContent = String(referenceVideosCache.length);
    renderVideoLibrary();
  } catch (err) {
    if (request !== videoListRequest) return;
    if (videoLibraryLoaded) { showPageToast(`Videos could not be refreshed: ${err.message}`); return; }
    vlVideoCrumb.hidden = true;
    referenceVideoGrid.replaceChildren();
    vlFolderGrid.hidden = false;
    vlFolderGrid.innerHTML = `<div class="vl-empty"><b>Videos could not be loaded.</b>${escapeHtml(err.message)}<br><button type="button" class="wp-btn" data-video-retry>Try again</button></div>`;
    vlFolderGrid.querySelector("[data-video-retry]").addEventListener("click", () => loadReferenceVideos());
  }
}

function vlVideoMatches(video, query, tagId) {
  if (tagId && !(video.tags || []).some(tag => tag.id === tagId)) return false;
  if (!query) return true;
  return [video.name, video.description, video.folder, video.subsystem, ...(video.tags || []).map(tag => tag.name)].join(" ").toLowerCase().includes(query);
}

// One of three views: the folder tiles; one folder's videos; or, while
// searching or filtering by tag, matching videos from every folder.
function renderVideoLibrary() {
  const query = videoSearch.value.trim().toLowerCase();
  const inFolder = videoFolder !== null;
  // Tag filter: tags that are on at least one video.
  const chosenTag = videoTagFilter.value;
  const tagOptions = videoTagsCache.filter(tag => tag.video_count);
  videoTagFilter.innerHTML = '<option value="">All tags</option>' + tagOptions.map(tag => `<option value="${escapeHtml(tag.id)}">${escapeHtml(tag.name)}</option>`).join("");
  videoTagFilter.value = tagOptions.some(tag => tag.id === chosenTag) ? chosenTag : "";
  const tagId = videoTagFilter.value;
  const searching = Boolean(query || tagId);
  const pool = inFolder ? referenceVideosCache.filter(video => vlVideoFolderId(video) === videoFolder) : referenceVideosCache;
  const list = filterLibrarySource("Videos", pool, referenceVideoGrid.id, renderVideoLibrary, "local").filter(video => vlVideoMatches(video, query, tagId));

  videoSearch.placeholder = inFolder ? "Search videos in this folder" : "Search all videos, tags or topics";
  videoSearch.setAttribute("aria-label", videoSearch.placeholder);
  const shown = inFolder || searching ? list.length : referenceVideosCache.length;
  document.getElementById("reference-video-count").textContent = `${shown} ${shown === 1 ? "video" : "videos"}`;
  vlVideoCrumb.hidden = !inFolder && !searching;
  document.getElementById("vl-video-title").textContent = inFolder ? vlFolderName(videoFolder) : "Search results";
  document.getElementById("vl-video-hint").textContent = inFolder ? `${pool.length} ${pool.length === 1 ? "video" : "videos"} in this folder` : "Across all folders";
  updateVisualLibraryActions();

  const showFolders = !inFolder && !searching && (librarySourceState.get("Videos")?.value || "all") === "all";
  vlFolderGrid.hidden = !showFolders;
  referenceVideoGrid.hidden = showFolders;
  if (showFolders) { renderVideoFolders(); referenceVideoGrid.replaceChildren(); return; }
  vlFolderGrid.replaceChildren();
  if (!list.length) {
    referenceVideoGrid.innerHTML = searching
      ? '<div class="vl-empty"><b>No video matches your search</b>Try another word, or choose All tags.</div>'
      : `<div class="vl-empty"><b>No videos in this folder yet</b>${canManageVideos() && videoFolder !== VL_NO_FOLDER ? "Use “Add video here” to upload the first one." : "Ask an administrator to add videos."}</div>`;
    return;
  }
  referenceVideoGrid.innerHTML = list.map(video => `
    <article class="vl-tile vl-video" data-video-id="${escapeHtml(video.id)}">
      <button type="button" class="vl-ph vl-thumb" data-video-watch aria-label="Watch ${escapeHtml(video.name)}">${video.imported ? "" : `<img src="${API_BASE}/reference/gallery/videos/${encodeURIComponent(video.id)}/thumbnail" alt="" loading="lazy">`}<span class="vl-play" aria-hidden="true">${VL_ICONS.play}</span></button>
      <div class="vl-video-body">
        <b>${escapeHtml(video.name || "Untitled video")}</b>${libraryBadge(video)}
        ${video.description ? `<p>${escapeHtml(video.description)}</p>` : ""}
        <div class="vl-chips vl-chips--card">${video.tags?.length ? videoTagMarkup(video.tags) : '<span class="vl-hint">No tags added</span>'}</div>
        ${inFolder ? "" : `<span class="vl-hint vl-video-folder">In ${escapeHtml(vlFolderName(vlVideoFolderId(video)) || "Not in a folder")}</span>`}
        <div class="vl-video-foot">${canManageVideos() && !video.imported && video._provenance?.source !== "default" ? `<button type="button" class="wp-btn wp-btn--sm" data-video-edit aria-label="Edit ${escapeHtml(video.name)}">${VL_ICONS.edit}Edit</button>` : "<span></span>"}<button type="button" class="wp-btn wp-btn--primary wp-btn--sm" data-video-watch aria-label="Watch ${escapeHtml(video.name)}">${VL_ICONS.play}Watch</button></div>
      </div>
    </article>`).join("");
}

function renderVideoFolders() {
  const tiles = videoFoldersCache.map(folder => ({ ...folder }));
  if (referenceVideosCache.some(video => !video.folder_id)) tiles.push({ id: VL_NO_FOLDER, name: "Not in a folder" });
  if (!tiles.length) {
    vlFolderGrid.innerHTML = `<div class="vl-empty"><b>No videos yet</b>${canManageVideos() ? "Use “Upload video” to add the first training or procedure video." : "Ask an administrator to add training videos."}</div>`;
    return;
  }
  vlFolderGrid.innerHTML = tiles.map(tile => {
    const videos = referenceVideosCache.filter(video => vlVideoFolderId(video) === tile.id);
    const cover = videos[0] && !videos[0].imported ? `<img src="${API_BASE}/reference/gallery/videos/${encodeURIComponent(videos[0].id)}/thumbnail" alt="" loading="lazy">` : "";
    return `<button type="button" class="vl-tile vl-folder" data-video-folder="${escapeHtml(tile.id)}">
      <span class="vl-ph vl-folder-cover">${cover}<span class="vl-folder-icon" aria-hidden="true">${VL_ICONS.folder}</span></span>
      <span class="vl-tile-body"><b>${escapeHtml(tile.name)}</b>${importedBadge(tile)}<small>${videos.length} ${videos.length === 1 ? "video" : "videos"}</small></span>
    </button>`;
  }).join("");
}

function openVideoFolder(id, focus = true) {
  videoFolder = id;
  videoSearch.value = "";
  videoTagFilter.value = "";
  renderVideoLibrary();
  if (focus) document.getElementById("vl-video-back").focus();
}

vlFolderGrid.addEventListener("click", event => {
  const tile = event.target.closest("[data-video-folder]");
  if (tile) openVideoFolder(tile.dataset.videoFolder);
});
document.getElementById("vl-video-back").addEventListener("click", () => {
  const folder = videoFolder;
  videoFolder = null;
  videoSearch.value = "";
  videoTagFilter.value = "";
  renderVideoLibrary();
  (folder && vlFolderGrid.querySelector(`[data-video-folder="${CSS.escape(folder)}"]`) || videoSearch).focus();
});
referenceVideoGrid.addEventListener("click", event => {
  const card = event.target.closest("[data-video-id]");
  const video = card && referenceVideosCache.find(item => item.id === card.dataset.videoId);
  if (!video) return;
  if (event.target.closest("[data-video-watch]")) openReferenceVideoPlayer(video.id, event.target.closest("button"));
  else if (event.target.closest("[data-video-edit]")) openReferenceVideoUpload(video, event.target.closest("button"));
});
videoSearch.addEventListener("input", renderVideoLibrary);
videoTagFilter.addEventListener("change", renderVideoLibrary);

// -------- Gallery --------

async function loadGalleryCategories() {
  if (!galleryCategoriesCache.length) galleryCategoriesEl.innerHTML = '<div class="vl-empty">Loading the picture library…</div>';
  const generation = assistantConversationGeneration;
  try {
    const res = await fetch(API_BASE + "/reference/gallery/categories");
    if (handleUnauthorized(res)) return;
    const data = await res.json();
    if (!galleryCategoriesCache.length && generation === assistantConversationGeneration && currentUser) {
      galleryCategoriesCache = (data.categories || []).map(item => ({...item, thumbnail: API_BASE + "/library/images/thumbnail?url=" + encodeURIComponent(item.thumbnail)}));
      renderGalleryCategories();
    }
    const imported = await getImportedPresentation(["images"]);
    if (generation !== assistantConversationGeneration || !currentUser) return;
    galleryCategoriesCache = [...(data.categories || []).map(item => ({...item, thumbnail: API_BASE + "/library/images/thumbnail?url=" + encodeURIComponent(item.thumbnail)})), ...imported.pictureCategories];
    if (imported.error) showPageToast(imported.error);
    document.getElementById("vl-count-pictures").textContent = String(galleryCategoriesCache.reduce((sum, item) => sum + (Number(item.count) || 0), 0));
    renderGalleryCategories();
  } catch (err) {
    refDataLoaded.gallery = false; // try again next time the page opens
    galleryCategoriesEl.innerHTML = `<div class="vl-empty"><b>The picture library could not be loaded.</b>${escapeHtml(err.message)}</div>`;
  }
}

function renderGalleryCategories() {
  const query = document.getElementById("gallery-manual-search").value.trim().toLowerCase();
  const items = filterLibrarySource("Images", galleryCategoriesCache, galleryCategoriesEl.id, renderGalleryCategories).filter(item => !query || String(item.label || "").toLowerCase().includes(query));
  galleryCategoriesEl.innerHTML = items.map(item => `
    <button type="button" class="vl-tile" data-category="${escapeHtml(item.category)}" data-label="${escapeHtml(item.label)}">
      <span class="vl-ph is-loading"><span class="vl-image-fallback" aria-hidden="true">${VL_ICONS.image}</span><img data-lazy-src="${escapeHtml(item.thumbnail)}" alt="" loading="lazy"></span>
      <span class="vl-tile-body"><span class="vl-tile-title-row"><b>${escapeHtml(item.label)}</b>${libraryBadge(item, "default")}</span><small>${Number(item.count) || 0} ${Number(item.count) === 1 ? "picture" : "pictures"}</small></span>
    </button>`).join("")
    || (galleryCategoriesCache.length
      ? `<div class="vl-empty"><b>No manual matches “${escapeHtml(query)}”</b>Try a shorter name.</div>`
      : `<div class="vl-empty"><b>No pictures yet</b>${canManageVideos() ? "Use “Upload pictures” to add the first ones." : "Manual pictures will appear here."}</div>`);
  observeCatalogueImages(galleryCategoriesEl);
}

async function openGalleryCategory(category, label) {
  galleryCurrentCategory = category;
  galleryCurrentLabelText = label;
  galleryCategoriesView.style.display = "none";
  galleryImagesView.style.display = "block";
  galleryCurrentLabel.textContent = label;
  gallerySearch.value = "";
  updateVisualLibraryActions();
  await loadGalleryImages();
  galleryBackToCategories.focus();
}

async function loadGalleryImages() {
  galleryGrid.innerHTML = '<div class="vl-empty">Loading pictures…</div>';
  document.getElementById("gallery-more").replaceChildren();
  const generation = assistantConversationGeneration;
  const category = galleryCurrentCategory;
  try {
    const source = galleryCategoriesCache.find(item => item.category === category);
    if (source?.imported) {
      const query = gallerySearch.value.trim().toLowerCase();
      galleryCurrentImages = source.images.filter(image => !query || image.name.toLowerCase().includes(query));
      galleryVisibleCount = 60; renderGalleryGrid(); return;
    }
    const params = new URLSearchParams({ category: galleryCurrentCategory });
    if (gallerySearch.value.trim()) params.set("search", gallerySearch.value.trim());
    const res = await fetch(API_BASE + "/reference/gallery/images?" + params.toString());
    if (handleUnauthorized(res)) return;
    const data = await res.json();
    if (generation !== assistantConversationGeneration || category !== galleryCurrentCategory || !currentUser) return;
    galleryCurrentImages = (data.images || []).map(image => ({...image, thumbnail_url: API_BASE + "/library/images/thumbnail?url=" + encodeURIComponent(image.url)}));
    galleryVisibleCount = 60;
    renderGalleryGrid();
  } catch (err) {
    galleryGrid.innerHTML = `<div class="vl-empty"><b>Pictures could not be loaded.</b>${escapeHtml(err.message)}</div>`;
  }
}

function renderGalleryGrid() {
  const total = Number(galleryCategoriesCache.find(item => item.category === galleryCurrentCategory)?.count) || galleryCurrentImages.length;
  const searching = Boolean(gallerySearch.value.trim());
  document.getElementById("gallery-count").textContent = searching
    ? `${galleryCurrentImages.length} of ${total} pictures match`
    : `${total} ${total === 1 ? "picture" : "pictures"}`;
  // Large manuals have hundreds of pictures: draw them in batches.
  const sourceValue = librarySourceState.get("Images")?.value || "all";
  const visible = galleryCurrentImages.filter(image => sourceValue === "all" || (image._provenance?.source || (image.imported ? "imported" : "default")) === sourceValue || image.provenance?.source_ship_id === sourceValue).slice(0, galleryVisibleCount);
  galleryGrid.innerHTML = visible.map((img, i) => `
    <button type="button" class="vl-tile" data-index="${galleryCurrentImages.indexOf(img)}" aria-label="Open picture: ${escapeHtml(img.name)}">
      <span class="vl-ph is-loading"><span class="vl-image-fallback" aria-hidden="true">${VL_ICONS.image}</span><img data-lazy-src="${escapeHtml(img.thumbnail_url || img.url)}" alt="" loading="lazy"></span>
      <span class="vl-tile-body"><span class="vl-tile-title-row"><b>${escapeHtml(img.name)}</b>${libraryBadge(img, "default")}</span></span>
    </button>
  `).join("") || (searching
    ? `<div class="vl-empty"><b>No picture matches “${escapeHtml(gallerySearch.value.trim())}”</b>Try another word or clear the search.</div>`
    : `<div class="vl-empty"><b>No pictures in this manual yet</b>${canManageVideos() ? "Use “Add pictures here” to add some." : ""}</div>`);
  const left = galleryCurrentImages.length - visible.length;
  document.getElementById("gallery-more").innerHTML = left > 0
    ? `<button type="button" class="wp-btn" id="gallery-show-more">Show ${Math.min(60, left)} more pictures</button><span class="vl-hint">Showing ${visible.length} of ${galleryCurrentImages.length}</span>`
    : "";
  observeCatalogueImages(galleryGrid);
}

galleryGrid.addEventListener("click", event => {
  const tile = event.target.closest("[data-index]");
  if (tile) openLightbox(Number(tile.dataset.index), galleryCurrentLabelText, tile);
});
document.getElementById("gallery-more").addEventListener("click", event => {
  if (!event.target.closest("#gallery-show-more")) return;
  const first = galleryVisibleCount;
  galleryVisibleCount += 60;
  renderGalleryGrid();
  galleryGrid.querySelector(`[data-index="${first}"]`)?.focus();
});
galleryCategoriesEl.addEventListener("click", event => {
  const card = event.target.closest("[data-category]");
  if (card) openGalleryCategory(card.dataset.category, card.dataset.label);
});
document.getElementById("gallery-manual-search").addEventListener("input", renderGalleryCategories);

let gallerySearchDebounce = null;
gallerySearch.addEventListener("input", () => {
  clearTimeout(gallerySearchDebounce);
  gallerySearchDebounce = setTimeout(loadGalleryImages, 250);
});

galleryBackToCategories.addEventListener("click", () => {
  const category = galleryCurrentCategory;
  galleryImagesView.style.display = "none";
  galleryCategoriesView.style.display = "block";
  galleryCurrentCategory = null;
  updateVisualLibraryActions();
  galleryCategoriesEl.querySelector(`[data-category="${CSS.escape(category || "")}"]`)?.focus();
});

// -------- Lightbox --------

function openLightbox(index, label = "Pictures", trigger = document.activeElement) {
  lightboxIndex = index;
  lightboxLabel = label || "Pictures";
  lightboxReturnFocus = trigger;
  renderLightbox();
  lightboxOverlay.style.display = "flex";
  lightboxClose.focus();
}

function renderLightbox() {
  const img = galleryCurrentImages[lightboxIndex];
  if (!img) return;
  lightboxImg.style.width = "";
  lightboxImg.src = img.url;
  lightboxImg.alt = img.name;
  document.getElementById("lightbox-eyebrow").textContent = lightboxLabel;
  lightboxCaption.textContent = img.imported ? img.name + " · Imported · " + img.provenance.source_name + " · Read-only · Package " + img.provenance.package_id : img.name;
  lightboxImg.onerror = () => { lightboxCaption.textContent = "Picture is unavailable. Refresh the gallery to try again."; };
  document.getElementById("lightbox-count").textContent = `${lightboxIndex + 1} of ${galleryCurrentImages.length}`;
  lightboxPrev.disabled = lightboxIndex <= 0;
  lightboxNext.disabled = lightboxIndex >= galleryCurrentImages.length - 1;
}

function closeLightbox() {
  if (lightboxOverlay.style.display !== "flex") return;
  lightboxOverlay.style.display = "none";
  lightboxImg.src = "";
  if (lightboxReturnFocus?.isConnected) lightboxReturnFocus.focus();
  lightboxReturnFocus = null;
}

function lightboxStep(delta) {
  const next = lightboxIndex + delta;
  if (next < 0 || next >= galleryCurrentImages.length) return;
  lightboxIndex = next;
  renderLightbox();
}

// Fit the picture to the frame; small pictures grow at most 4x so they stay legible, not blurred.
lightboxImg.addEventListener("load", () => {
  const stage = lightboxImg.parentElement.getBoundingClientRect();
  const { naturalWidth: width, naturalHeight: height } = lightboxImg;
  if (!width || !height || !stage.width) return;
  const scale = Math.min(stage.width / width, stage.height / height, 4);
  lightboxImg.style.width = `${Math.round(width * scale)}px`;
});
lightboxClose.addEventListener("click", closeLightbox);
lightboxPrev.addEventListener("click", () => lightboxStep(-1));
lightboxNext.addEventListener("click", () => lightboxStep(1));
lightboxOverlay.addEventListener("click", e => { if (e.target === lightboxOverlay) closeLightbox(); });
document.addEventListener("keydown", e => {
  if (lightboxOverlay.style.display !== "flex") return;
  if (e.key === "Escape") closeLightbox();
  if (e.key === "ArrowLeft") lightboxStep(-1);
  if (e.key === "ArrowRight") lightboxStep(1);
  // Keep keyboard focus inside the viewer.
  if (e.key === "Tab") {
    const controls = [...lightboxOverlay.querySelectorAll("button")].filter(button => !button.disabled);
    const first = controls[0], last = controls[controls.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }
});

// -------- Safety --------

// Safety checks page: the manual's warnings (/reference/safety) grouped by
// risk level, plus its safety equipment, first aid and general practices.
let safetyMeta = null;      // the rest of /reference/safety (equipment, first aid, practices, source)
let safetyLevel = "all";
const scEmpty = document.getElementById("sc-empty");
const SAFETY_LEVELS = {
  CRITICAL: { name: "Critical", tone: "red", title: "Do not begin until checked", help: "Stop and complete these checks before work begins.", note: "Stop and check first", icon: "warn" },
  HIGH: { name: "High", tone: "orange", title: "High-risk checks", help: "Complete these precautions before handling the equipment.", note: "Before handling", icon: "bolt" },
  MEDIUM: { name: "Medium", tone: "blue", title: "Medium-risk checks", help: "Keep these precautions in place during the task.", note: "During the task", icon: "shield" },
  LOW: { name: "Low", tone: "slate", title: "Low-risk checks", help: "Use these good-practice checks during the task.", note: "Good practice", icon: "shield" },
};
const SAFETY_ICONS = {
  warn: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>',
  bolt: '<path d="M13 3 5 13.5h6L10 21l9-11h-6z"/>',
  shield: '<path d="M12 3 4.5 6v5.5c0 4.5 3.2 8 7.5 9.5 4.3-1.5 7.5-5 7.5-9.5V6z"/><path d="m9 12 2.2 2.2L15.5 10"/>',
  all: '<rect x="4" y="4" width="4" height="16" rx="1"/><rect x="10" y="4" width="4" height="16" rx="1"/><path d="m14.5 5.5 3.5-1 3 14-3.5 1z"/>',
  mech: '<path d="M12 3v6M9 9h6l-1 4a2 2 0 1 1-4 0zM5 21h14M12 15v6"/>',
  rf: '<circle cx="12" cy="12" r="2"/><path d="M7.5 7.5a6.4 6.4 0 0 0 0 9M16.5 7.5a6.4 6.4 0 0 1 0 9M4.5 4.5a10.6 10.6 0 0 0 0 15M19.5 4.5a10.6 10.6 0 0 1 0 15"/>',
  chem: '<path d="M9 3h6M10 3v6l-5.5 9.5A1.5 1.5 0 0 0 5.8 21h12.4a1.5 1.5 0 0 0 1.3-2.5L14 9V3M8 15h8"/>',
  equip: '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8M12 17v4"/>',
  weather: '<path d="M7 18a4 4 0 0 1-.5-8A5.5 5.5 0 0 1 17 9a4.5 4.5 0 0 1 0 9zM9 21l1-2M14 21l1-2"/>',
  drop: '<path d="M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11z"/>',
  ground: '<path d="M12 3v9M5 12h14M7.5 16h9M10 20h4"/>',
  door: '<path d="M5 21V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v17M3 21h18M13 12h.01"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  gear: '<path d="M12 3 4.5 6v5.5c0 4.5 3.2 8 7.5 9.5 4.3-1.5 7.5-5 7.5-9.5V6z"/>',
  cross: '<path d="M9 3h6v6h6v6h-6v6H9v-6H3V9h6z"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="m3.5 6 1 1 2-2M3.5 12l1 1 2-2M3.5 18l1 1 2-2"/>',
};
const SAFETY_HAZARD_ICON = {
  "electrical hazard": "bolt", "mechanical hazard": "mech", "rf radiation": "rf", "chemical hazard": "chem",
  "equipment damage": "equip", "weather hazard": "weather", "equipment protection": "equip", "cleaning": "drop",
  "grounding": "ground", "equipment access": "door",
};
const scSvg = name => `<svg viewBox="0 0 24 24" aria-hidden="true">${SAFETY_ICONS[name] || SAFETY_ICONS.warn}</svg>`;
const safetyLevelOf = warning => (SAFETY_LEVELS[String(warning.severity || "").toUpperCase()] ? String(warning.severity).toUpperCase() : "LOW");
// Sentence-style hazard names ("Electrical hazard"), whatever the source casing.
const safetyHazardName = category => {
  const text = String(category || "Safety").trim();
  return text.charAt(0).toUpperCase() + text.slice(1).toLowerCase().replace(/\brf\b/g, "RF").replace(/\besd\b/g, "ESD");
};

// Search highlight, then bold the manual's own capitalised commands
// ("POWER MUST BE SWITCHED OFF", "NEVER") so they stand out as in print.
function safetyText(text) {
  let html = escapeHtml(text);
  const query = safetySearch.value.trim();
  if (query) {
    const pattern = escapeHtml(query).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    html = html.replace(new RegExp(`(${pattern})`, "gi"), "<mark>$1</mark>");
  }
  return html.replace(/\b(?=[A-Z ]*[A-Z]{4})[A-Z]{2,}(?: [A-Z]{2,})*\b/g, "<b>$&</b>");
}

async function loadSafety() {
  safetyList.innerHTML = '<div class="wp-empty">Loading safety warnings…</div>';
  try {
    const res = await fetch(API_BASE + "/reference/safety");
    const data = await res.json();
    if (!res.ok || data.success === false) throw new Error(data.message || "The safety warnings could not be loaded");
    safetyMeta = data.data || {};
    safetyDataCache = safetyMeta.critical_warnings || [];
    renderSafety();
  } catch (err) {
    refDataLoaded.safety = false; // try again next time the page opens
    safetyList.innerHTML = `<div class="wp-empty"><b>Safety warnings could not be loaded.</b>${escapeHtml(err.message)}</div>`;
  }
}

function renderSafety() {
  const all = safetyDataCache || [];
  const query = safetySearch.value.trim().toLowerCase();
  const counts = { all: all.length };
  all.forEach(warning => { const level = safetyLevelOf(warning); counts[level] = (counts[level] || 0) + 1; });
  const levels = ["CRITICAL", "HIGH", "MEDIUM", "LOW"].filter(level => level !== "LOW" || counts.LOW);
  document.getElementById("sc-kpis").innerHTML = [["all", "All warnings", "Every check", "blue", "all"], ...levels.map(level => [level, SAFETY_LEVELS[level].name, SAFETY_LEVELS[level].note, SAFETY_LEVELS[level].tone, SAFETY_LEVELS[level].icon])]
    .map(([key, label, note, tone, icon]) => {
      const active = safetyLevel === key;
      return `<button type="button" class="wp-kpi sc-tone--${tone}${active ? " is-active" : ""}" data-safety-level="${key}" aria-pressed="${active}"><span class="wp-kpi-icon" aria-hidden="true">${scSvg(icon)}</span><span><b>${counts[key] || 0}</b><small>${label}</small><em>${note}</em></span></button>`;
    }).join("");

  const sections = levels.filter(level => safetyLevel === "all" || safetyLevel === level).map(level => {
    const items = all.filter(warning => safetyLevelOf(warning) === level
      && (!query || `${warning.category} ${warning.warning} ${warning.requirement} ${warning.additional_precaution}`.toLowerCase().includes(query)));
    if (!items.length) return "";
    const info = SAFETY_LEVELS[level];
    return `<section class="sc-section sc-tone--${info.tone}" aria-label="${info.name} risk">
      <div class="sc-section-head"><div><h2>${info.title}</h2><p>${info.help}</p></div><span class="sc-count">${items.length} ${items.length === 1 ? "warning" : "warnings"}</span></div>
      <div class="sc-grid">${items.map(warning => `<article class="sc-card">
        <div class="sc-card-head"><span class="sc-hazard-icon">${scSvg(SAFETY_HAZARD_ICON[String(warning.category || "").toLowerCase()] || "warn")}</span><span class="sc-hazard">${escapeHtml(safetyHazardName(warning.category))}</span><span class="sc-chip">${info.name}</span>${provenanceBadge(warning)}</div>
        <h3>${safetyText(warning.warning || "")}</h3>
        <div class="sc-rows">
          ${warning.requirement ? `<div class="sc-row sc-row--do"><small>${scSvg("check")}What to do</small>${safetyText(warning.requirement)}</div>` : ""}
          ${warning.additional_precaution ? `<div class="sc-row"><small>${scSvg("warn")}Take care</small>${safetyText(warning.additional_precaution)}</div>` : ""}
        </div>
      </article>`).join("")}</div>
    </section>`;
  }).join("");
  safetyList.innerHTML = sections;
  scEmpty.hidden = Boolean(sections) || !all.length;
  if (!all.length) safetyList.innerHTML = '<div class="wp-empty"><b>No safety warnings are listed yet.</b>The manual\'s warnings will appear here.</div>';
  renderSafetyExtras(!query && safetyLevel === "all");
}

// The manual's safety equipment, first aid and general practices. Shown with
// the full list; hidden while searching or looking at one risk level.
function renderSafetyExtras(show) {
  const meta = safetyMeta || {};
  const equipment = Array.isArray(meta.safety_equipment_required) ? meta.safety_equipment_required : [];
  const firstAid = Array.isArray(meta.first_aid_electric_shock) ? meta.first_aid_electric_shock : [];
  const practices = Array.isArray(meta.general_safety_practices) ? meta.general_safety_practices.filter(Boolean) : [];
  const extras = document.getElementById("sc-extras");
  extras.hidden = !show;
  extras.innerHTML = !show ? "" : [
    equipment.length ? `<section class="sc-section sc-tone--teal" aria-labelledby="sc-equipment-title">
      <div class="sc-section-head"><div><h2 id="sc-equipment-title">Safety equipment to wear</h2><p>Put these on before the tasks listed for each item.</p></div><span class="sc-count">${equipment.length} items</span></div>
      <div class="sc-grid sc-grid--small">${equipment.map(item => `<article class="sc-card sc-card--plain">
        <div class="sc-card-head"><span class="sc-hazard-icon">${scSvg("gear")}</span><h3>${escapeHtml(item.equipment || "")}</h3>${provenanceBadge(item)}</div>
        ${item.purpose ? `<p class="sc-purpose">${escapeHtml(item.purpose)}</p>` : ""}
        ${Array.isArray(item.mandatory_for) && item.mandatory_for.length ? `<div class="sc-row"><small>Required for</small><div class="sc-tags">${item.mandatory_for.map(task => `<span>${escapeHtml(task)}</span>`).join("")}</div></div>` : ""}
      </article>`).join("")}</div>
    </section>` : "",
    firstAid.length ? `<section class="sc-section sc-tone--red" aria-labelledby="sc-firstaid-title">
      <div class="sc-section-head"><div><h2 id="sc-firstaid-title">First aid for electric shock</h2><p>Follow these steps in order.</p></div><span class="sc-count">${firstAid.length} steps</span></div>
      <ol class="sc-steps">${firstAid.map((step, index) => `<li class="sc-card sc-card--plain"><span class="sc-step-no" aria-hidden="true">${escapeHtml(step.step || index + 1)}</span><div><h3>${safetyText(step.action || "")}</h3>${step.details ? `<p>${safetyText(step.details)}</p>` : ""}</div></li>`).join("")}</ol>
    </section>` : "",
    practices.length ? `<section class="sc-section sc-tone--green" aria-labelledby="sc-practices-title">
      <div class="sc-section-head"><div><h2 id="sc-practices-title">General safety practices</h2><p>Good habits for every maintenance task.</p></div><span class="sc-count">${practices.length} practices</span></div>
      <ul class="sc-practices sc-card sc-card--plain">${practices.map(practice => `<li>${scSvg("check")}<span>${safetyText(practice)}</span></li>`).join("")}</ul>
    </section>` : "",
  ].join("");
  const source = [meta.document_title, meta.source, meta.document_number].filter(Boolean).join(" · ");
  document.getElementById("sc-source").textContent = source ? `Source: ${source}` : "";
}

safetySearch.addEventListener("input", renderSafety);
document.getElementById("sc-kpis").addEventListener("click", event => {
  const card = event.target.closest("[data-safety-level]");
  if (!card) return;
  safetyLevel = card.dataset.safetyLevel;
  renderSafety();
});
document.getElementById("sc-clear").addEventListener("click", () => {
  safetySearch.value = "";
  safetyLevel = "all";
  renderSafety();
  safetySearch.focus();
});
// "/" jumps to the search box on this page (not while typing elsewhere).
document.addEventListener("keydown", event => {
  if (event.key !== "/" || safetyLibraryScreen.style.display !== "flex" || event.ctrlKey || event.metaKey || event.altKey) return;
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "") || document.activeElement?.isContentEditable) return;
  event.preventDefault();
  safetySearch.focus();
});

// -------- Tools --------

let toolsCatalogFetchPromise = null;
let toolsCatalogMeta = null; // source document, document number and notes

// Shared loader: the Assistant chat (to turn a "TOOLS REQUIRED" mention into
// a link when the tool is in the catalogue) and the Tools & Equipment screen
// both need this list, so fetch it once and let both read the same cache.
function ensureToolsCatalog() {
  if (!currentUser?.token) return Promise.resolve([]);
  if (Array.isArray(toolsDataCache)) return Promise.resolve(toolsDataCache);
  if (!toolsCatalogFetchPromise) {
    const token = currentUser.token;
    toolsCatalogFetchPromise = fetch(API_BASE + "/reference/tools")
      .then(res => { if (!res.ok) throw new Error("Tools unavailable"); return res.json(); })
      .then(async data => {
        if (currentUser?.token !== token) return [];
        toolsDataCache = (data.data && data.data.tools) || []; toolsCatalogMeta = data.data || {};
        if (toolsLibraryScreen.style.display === "flex") { renderToolsNotes(); renderTools(); }
        const imported = await getImportedPresentation(["tools"]);
        if (currentUser?.token !== token) return [];
        toolsDataCache = [...((data.data && data.data.tools) || []), ...imported.tools];
        toolsCatalogMeta = data.data || {};
        if (toolsLibraryScreen.style.display === "flex") renderTools();
        return toolsDataCache;
      })
      .catch(() => {
        toolsCatalogFetchPromise = null;
        return [];
      });
  }
  return toolsCatalogFetchPromise;
}

// Preload after authenticated header initialization; never query operational APIs on login.

function normalizeToolName(value) {
  return String(value || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}

function findToolInCatalog(name) {
  const target = normalizeToolName(name);
  if (!target || !Array.isArray(toolsDataCache)) return null;
  const exact = toolsDataCache.find(tool => normalizeToolName(tool.name) === target);
  if (exact) return exact;
  // Catalogue and chat text don't always agree on parenthetical part numbers
  // ("Standard Tool Set" vs "Standard Tool Set (FACOM CM.EL33)"), so fall
  // back to a substring match in either direction.
  return toolsDataCache.find(tool => {
    const catalogName = normalizeToolName(tool.name);
    return catalogName && (target.includes(catalogName) || catalogName.includes(target));
  }) || null;
}

function toolDetailCardHtml(tool) {
  return `
    <div class="tool-detail-image">${tool.image_url ? `<img src="${escapeHtml(tool.image_original_url || tool.image_url)}" alt="${escapeHtml(tool.name || "Tool")}" loading="lazy">` : `<span aria-hidden="true">TOOL</span>`}</div>
    <dl>
      <div><dt>CATEGORY</dt><dd>${escapeHtml(tool.category || "General tool")}</dd></div>
      <div><dt>SPECIFICATION</dt><dd>${escapeHtml(tool.specification || "Not recorded")}</dd></div>
      <div><dt>QUANTITY</dt><dd>${escapeHtml(tool.quantity || "Not recorded")}</dd></div>
      <div><dt>USAGE</dt><dd>${escapeHtml(tool.usage || "Not recorded")}</dd></div>
    </dl>
  `;
}

let toolDetailOpener = null;
async function openToolDetail(name) {
  toolDetailOpener = document.activeElement;
  toolDetailTitle.textContent = name;
  toolDetailContent.innerHTML = '<div class="reference-library-loading">Loading tool details...</div>';
  toolDetailOverlay.hidden = false;
  toolDetailOverlay.querySelector(".logbook-detail-close").focus();
  await ensureToolsCatalog();
  const tool = findToolInCatalog(name);
  toolDetailTitle.textContent = tool?.name || name;
  toolDetailContent.innerHTML = tool
    ? toolDetailCardHtml(tool)
    : `<p>This tool is not listed in the Tools &amp; Equipment reference.</p>`;
}

function closeToolDetail() {
  if (toolDetailOverlay.hidden) return;
  toolDetailOverlay.hidden = true;
  // Back to the card or link that opened it.
  if (toolDetailOpener?.isConnected) toolDetailOpener.focus();
  toolDetailOpener = null;
}
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && toolDetailOverlay && !toolDetailOverlay.hidden) closeToolDetail();
});

toolDetailOverlay.querySelectorAll("[data-tool-detail-close]").forEach(button => {
  button.addEventListener("click", closeToolDetail);
});

// Event delegation: chat messages are re-rendered often, so bind once on the
// log container rather than re-attaching a listener per tool chip.
chatLog.addEventListener("click", event => {
  const chip = event.target.closest(".tool-chip-link");
  if (chip) openToolDetail(chip.dataset.tool);
});

// Tools & equipment page: the maintenance manual's tool list (/reference/tools)
// as searchable cards, filtered by category. The cards are information only.
let toolsCategory = "All";
const toolsChips = document.getElementById("tools-chips");
const toolsCount = document.getElementById("tools-count");
const toolsEmpty = document.getElementById("tools-empty");
// Category -> [icon, colour token]. Unknown categories use the general tool icon.
const TOOL_CATEGORY_STYLE = {
  "Crimping & Removal": ["crimp", "blue"], "Insertion & Extraction": ["insert", "purple"], "Measurement": ["measure", "green"],
  "Storage": ["storage", "orange"], "Power": ["power", "red"], "Chemicals": ["chem", "teal"], "Torque Tools": ["torque", "slate"],
  "Safety Equipment": ["shield", "red"], "Cleaning": ["clean", "teal"], "Lubrication": ["drop", "amber"], "Hand Tools": ["hand", "slate"],
  "Adhesives": ["tube", "purple"], "Electronics Tools": ["chip", "blue"], "Consumables": ["box", "slate"], "Painting": ["brush", "orange"],
  "Access Equipment": ["ladder", "green"], "Testing": ["gauge", "green"], "Replacement Parts": ["cog", "slate"],
};
const TOOL_ICONS = {
  crimp: '<path d="M5 4 11 12 5 20M19 4l-6 8 6 8"/><circle cx="12" cy="12" r="1.6"/>',
  insert: '<path d="M3 12h10M13 8v8M13 10h7a1 1 0 0 1 1 1v2a1 1 0 0 1-1 1h-7"/>',
  measure: '<path d="M4 17a8 8 0 1 1 16 0z"/><path d="m12 17 4-6M7 21h10"/>',
  storage: '<rect x="3" y="8" width="18" height="12" rx="2"/><path d="M8 8V5h8v3M3 13h18M11 13v2h2v-2"/>',
  power: '<path d="M13 3 5 13.5h6L10 21l9-11h-6z"/>',
  chem: '<path d="M9 3h6M10 3v6l-5.5 9.5A1.5 1.5 0 0 0 5.8 21h12.4a1.5 1.5 0 0 0 1.3-2.5L14 9V3M8 15h8"/>',
  torque: '<path d="M3 18 15 6a4 4 0 0 1 5.5 5.5L8.5 21.5M15 6l3 3"/>',
  shield: '<path d="M12 3 4.5 6v5.5c0 4.5 3.2 8 7.5 9.5 4.3-1.5 7.5-5 7.5-9.5V6z"/><path d="m9 12 2.2 2.2L15.5 10"/>',
  clean: '<path d="M9 3h6l-1 5h-4zM8 8h8l1 13H7z"/><path d="M15 3h3"/>',
  drop: '<path d="M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11z"/>',
  hand: '<path d="M14.5 6.5a4 4 0 0 0 5 5L21 13l-8 8a2.1 2.1 0 0 1-3-3l8-8zM14.5 6.5 16 5l3 3"/>',
  tube: '<path d="M7 3h10v4l-2 2v12H9V9L7 7z"/><path d="M9 13h6"/>',
  chip: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
  box: '<path d="m12 3 8.5 4.5v9L12 21l-8.5-4.5v-9z"/><path d="M3.5 7.5 12 12l8.5-4.5M12 12v9"/>',
  brush: '<path d="M18 3 9 12M7 14a3 3 0 0 0-3 3c0 2-1 3-1 3s4 1 6-1a3 3 0 0 0 0-4z"/><path d="m9 12 3 3"/>',
  ladder: '<path d="M7 3v18M17 3v18M7 7h10M7 12h10M7 17h10"/>',
  gauge: '<circle cx="12" cy="12" r="9"/><path d="m12 12 4-3M12 7v1M7 12h1M16 12h1"/>',
  cog: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1"/>',
};

function toolStyle(tool) {
  return TOOL_CATEGORY_STYLE[tool.category] || ["hand", "slate"];
}

function toolHighlight(text) {
  const safe = escapeHtml(text);
  const query = toolsSearch.value.trim();
  if (!query) return safe;
  const pattern = escapeHtml(query).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return safe.replace(new RegExp(`(${pattern})`, "gi"), "<mark>$1</mark>");
}

async function loadTools() {
  toolsBody.innerHTML = '<div class="wp-empty">Loading tools and equipment…</div>';
  toolsCount.textContent = "";
  const tools = await ensureToolsCatalog();
  if (!tools.length && !Array.isArray(toolsDataCache)) {
    // ensureToolsCatalog resets itself on failure, so the next visit retries.
    refDataLoaded.tools = false;
    toolsBody.innerHTML = '<div class="wp-empty"><b>Tools and equipment could not be loaded.</b>Check that NAVIKA is running, then open this page again.</div>';
    return;
  }
  renderToolsNotes();
  renderTools();
}

function renderToolsNotes() {
  const meta = toolsCatalogMeta || {};
  const notes = Array.isArray(meta.notes) ? meta.notes.filter(Boolean) : [];
  const source = [meta.document_title, meta.source, meta.document_number].filter(Boolean).join(" · ");
  document.getElementById("tools-notes").hidden = !notes.length && !source;
  document.getElementById("tools-notes-list").innerHTML = notes.map(note => `<li>${escapeHtml(note)}</li>`).join("");
  document.getElementById("tools-source").textContent = source ? `Source: ${source}` : "";
}

function renderTools() {
  const all = filterLibrarySource("Tools", toolsDataCache || [], toolsBody.id, renderTools);
  const query = toolsSearch.value.trim().toLowerCase();
  const categories = [...new Set(all.map(tool => tool.category || "General tool"))];
  if (toolsCategory !== "All" && !categories.includes(toolsCategory)) toolsCategory = "All";
  toolsChips.innerHTML = ["All", ...categories].map(category => {
    const count = category === "All" ? all.length : all.filter(tool => (tool.category || "General tool") === category).length;
    const active = category === toolsCategory;
    return `<button type="button" class="tools-chip${active ? " is-active" : ""}" data-tools-category="${escapeHtml(category)}" aria-pressed="${active}">${escapeHtml(category)}<i>${count}</i></button>`;
  }).join("");

  const items = all.filter(tool =>
    (toolsCategory === "All" || (tool.category || "General tool") === toolsCategory)
    && (!query || `${tool.name} ${tool.usage} ${tool.specification} ${tool.category}`.toLowerCase().includes(query)));
  toolsCount.textContent = items.length === all.length ? `${all.length} tools and equipment` : `${items.length} of ${all.length} tools shown`;
  toolsEmpty.hidden = Boolean(items.length) || !all.length;
  toolsBody.hidden = !items.length && Boolean(all.length);
  toolsBody.innerHTML = items.map(tool => {
    const [icon, tone] = toolStyle(tool);
    const name = tool.name || "Unnamed tool";
    const tile = tool.image_url
      ? `<span class="tools-tile tools-tile--photo is-loading"><svg viewBox="0 0 24 24" aria-hidden="true">${TOOL_ICONS[icon]}</svg><img data-lazy-src="${escapeHtml(tool.image_url)}" alt="" loading="lazy"></span>`
      : `<span class="tools-tile" aria-hidden="true"><svg viewBox="0 0 24 24">${TOOL_ICONS[icon]}</svg></span>`;
    return `<article class="tools-card tools-tone--${tone}" data-tool-name="${escapeHtml(name)}">
      <span class="tools-card-head">${tile}<span class="tools-card-copy"><span class="tools-card-label-row"><span class="tools-cat">${escapeHtml(tool.category || "General tool")}</span>${provenanceBadge(tool)}</span><b>${toolHighlight(name)}</b>${tool.usage ? `<span class="tools-use">${toolHighlight(tool.usage)}</span>` : ""}</span></span>
      <span class="tools-meta"><span><small>Specification</small><span class="${tool.specification ? "" : "tools-nr"}">${tool.specification ? toolHighlight(tool.specification) : "Not recorded"}</span></span><span class="tools-qty"><small>Quantity</small><span>${escapeHtml(tool.quantity || "Not recorded")}</span></span></span>
    </article>`;
  }).join("") || (all.length ? "" : '<div class="wp-empty"><b>No tools are listed yet.</b>The maintenance manual\'s tool list will appear here.</div>');
  observeCatalogueImages(toolsBody);
}

toolsSearch.addEventListener("input", (...args) => { window.navikaToolsSearchDebounce ||= debounceLibrary(renderTools); window.navikaToolsSearchDebounce(...args); });
toolsChips.addEventListener("click", event => {
  const chip = event.target.closest("[data-tools-category]");
  if (!chip) return;
  toolsCategory = chip.dataset.toolsCategory;
  renderTools();
});
document.getElementById("tools-clear").addEventListener("click", () => {
  toolsSearch.value = "";
  toolsCategory = "All";
  renderTools();
  toolsSearch.focus();
});
// "/" jumps to the search box on this page (not while typing elsewhere).
document.addEventListener("keydown", event => {
  if (event.key !== "/" || toolsLibraryScreen.style.display !== "flex" || event.ctrlKey || event.metaKey || event.altKey) return;
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "") || document.activeElement?.isContentEditable) return;
  event.preventDefault();
  toolsSearch.focus();
});

// -------- Specs --------

function formatSpecValue(val) {
  if (val === undefined || val === null || val === "") return "—";
  if (Array.isArray(val)) return val.map(formatSpecValue).join("<br>");
  if (typeof val === "object") {
    return Object.entries(val)
      .filter(([, v]) => v !== undefined && v !== null && v !== "")
      .map(([k, v]) => `<b>${escapeHtml(k.replace(/_/g, " "))}:</b> ${formatSpecValue(v)}`)
      .join("<br>");
  }
  return escapeHtml(String(val));
}

async function loadSpecs() {
  specsContent.innerHTML = "Loading...";
  try {
    const res = await fetch(API_BASE + "/reference/specs");
    const data = await res.json();
    renderSpecs(data.data || {});
  } catch (err) {
    specsContent.innerHTML = `<div>Connection error: ${escapeHtml(err.message)}</div>`;
  }
}

function renderSpecs(specs) {
  let html = "";

  if (specs.system_overview) {
    html += `<div class="spec-section"><h3>System Overview</h3><div class="spec-grid">`;
    html += Object.entries(specs.system_overview).map(([k, v]) => `
      <div class="spec-tile">
        <div class="spec-key">${escapeHtml(k.replace(/_/g, " "))}</div>
        <div class="spec-val">${formatSpecValue(v)}</div>
      </div>
    `).join("");
    html += `</div></div>`;
  }

  if (specs.technical_specifications) {
    html += `<div class="spec-section"><h3>Technical Specifications</h3><div class="spec-grid">`;
    html += Object.entries(specs.technical_specifications).map(([k, v]) => `
      <div class="spec-tile">
        <div class="spec-key">${escapeHtml(k.replace(/_/g, " "))}</div>
        <div class="spec-val">${formatSpecValue(v)}</div>
      </div>
    `).join("");
    html += `</div></div>`;
  }

  if (Array.isArray(specs.subsystems)) {
    html += `<div class="spec-section"><h3>Subsystems</h3><div class="spec-grid">`;
    html += specs.subsystems.map(s => `
      <div class="spec-tile">
        <div class="spec-key">${escapeHtml(s.subsystem || "")} — ${escapeHtml(s.full_name || "")}</div>
        <div class="spec-val">${formatSpecValue({ ...s.dimensions, ...s.dimensions_with_antidrip, weight_kg: s.weight_kg, notes: s.notes })}</div>
      </div>
    `).join("");
    html += `</div></div>`;
  }

  specsContent.innerHTML = html || "<div>No specification data available.</div>";
}

// ==================== SPARES & DEFECT HISTORY ====================

// Spares & requirements: the approved catalogue (/reference/spares), stock on
// hand and its history (/spares/stock; only administrators can change it),
// and consumption rolled up from the Logbook (/reference/spares/analytics).
let sparesDataCache = [];
let sparesLoaded = false;
let defectHistoryDebounce = null;
let sparesView = "catalogue"; // "catalogue" | "stock" | "consumption"
let consumptionDataCache = null;
let consumptionLoaded = false;
let sparesStock = { stock: {}, last_change: {}, movements: [], reasons: {}, can_adjust: false, loaded: false, error: "" };
const sparesFilter = { section: "all", query: "", location: "all", priority: "all", stock: "all" };
const sparesPages = { catalogue: 1, stock: 1 };
// Parts per page (0 = all). The person can change it under each list.
const SPARES_PAGE_SIZE = { catalogue: 24, stock: 25 };
const SPARES_PAGE_CHOICES = { catalogue: [12, 24, 48, 96, 0], stock: [25, 50, 100, 0] };
const sparesStockFilter = document.getElementById("spares-stock-filter");
const sparesSectionSeg = document.getElementById("spares-section-seg");
const sparesPartDialog = document.getElementById("spares-part-dialog");
const sparesAdjustDialog = document.getElementById("spares-adjust-dialog");
const sparesAdjustForm = document.getElementById("spares-adjust-form");
const sparesAdjustQty = document.getElementById("spares-adjust-qty");
const sparesAdjustSave = document.getElementById("spares-adjust-save");
let sparesAdjustState = { part: null, mode: "add", busy: false };

const SPARES_ICONS = {
  electrical: '<path d="M13 3 5 14h6l-1 7 8-11h-6z"/>',
  board: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
  display: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  power: '<rect x="3" y="7" width="15" height="10" rx="2"/><path d="M18 10h3v4h-3M8 10l-1.5 2.5h3L8 15"/>',
  tool: '<path d="M14.5 6.5a4 4 0 0 0 5 5L21 13l-8 8a2.1 2.1 0 0 1-3-3l8-8zM14.5 6.5 16 5l3 3"/>',
  part: '<path d="m12 3 8.5 4.5v9L12 21l-8.5-4.5v-9z"/><path d="M3.5 7.5 12 12l8.5-4.5M12 12v9"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  warn: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>',
};
const SPARES_STATUS = { in: ["In stock", "green"], low: ["Low stock", "orange"], out: ["Out of stock", "red"] };
const SPARES_PRIORITY = { HIGH: ["High", "red"], MEDIUM: ["Medium", "amber"], STANDARD: ["Standard", "grey"], LOW: ["Low", "grey"] };
const TOOL_SECTIONS = new Set(["Workshop tools", "Special maintenance tools", "STE / ATE equipment"]);

// Parts have no photos by default; a tile coloured by part type stands in.
function sparePartKind(item) {
  const name = String(item.name || "");
  if (/power supply|\bpsu\b|battery|\bups\b|rectifier|converter|charger/i.test(name)) return "power";
  if (/breaker|contactor|relay|fuse|switch|isolator|cable|connector|terminal|socket|plug/i.test(name)) return "electrical";
  if (/display|keyboard|monitor|screen|console|mouse/i.test(name)) return "display";
  if (/wrench|spanner|crimper|solder|plier|screwdriver|\bkey\b|drill|gauge|tool|tester|meter|oscilloscope|analy[sz]er/i.test(name)) return "tool";
  if (/card|board|unit|module|synthesi[sz]er|processor|amplifier|assembly|transceiver|receiver|transmitter|oscillator|filter/i.test(name)) return "board";
  return TOOL_SECTIONS.has(item.location) ? "tool" : "part";
}

function sparePartTile(item, size = "") {
  if (item.image_url) return `<span class="spares-tile spares-tile--photo ${size}"><img src="data:image/gif;base64,R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=" data-lazy-src="${escapeHtml(item.image_url)}" alt="" loading="lazy"></span>`;
  const kind = sparePartKind(item);
  return `<span class="spares-tile spares-tile--${kind} ${size}" aria-hidden="true"><svg viewBox="0 0 24 24">${SPARES_ICONS[kind === "part" ? "part" : kind]}</svg></span>`;
}

function spareRequired(item) {
  const value = Number(item.quantity);
  return Number.isFinite(value) && String(item.quantity).trim() !== "" ? value : null;
}
function spareStockOf(item) { return Number(sparesStock.stock[item.id] || 0); }
// Out when none on hand; Low when below the required quantity (only when one
// is recorded); otherwise In stock.
function spareStatus(item) {
  const stock = spareStockOf(item);
  const required = spareRequired(item);
  if (stock <= 0) return "out";
  if (required !== null && stock < required) return "low";
  return "in";
}
function spareStockPercent(item) {
  const required = spareRequired(item);
  if (required) return Math.min(100, spareStockOf(item) / required * 100);
  return spareStockOf(item) ? 100 : 0;
}
const spareChip = (label, tone) => `<span class="wp-chip wp-chip--${tone}">${escapeHtml(label)}</span>`;
const spareStatusChip = item => spareChip(...SPARES_STATUS[spareStatus(item)]);
const sparePriorityChip = item => spareChip(...(SPARES_PRIORITY[item.criticality] || [item.criticality || "Standard", "grey"]));
const spareCanAdjust = () => Boolean(sparesStock.can_adjust) && ["admin", "superadmin"].includes(currentUser?.role);
function spareDate(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? String(iso) : date.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}
function spareDelta(delta) {
  const value = Number(delta) || 0;
  return `<span class="spares-delta ${value > 0 ? "spares-delta--in" : value < 0 ? "spares-delta--out" : ""}">${value > 0 ? "+" : ""}${value}</span>`;
}
function spareMovementTitle(movement) {
  if (movement.type === "logbook" && Number(movement.delta) < 0) return `Used in Logbook <span class="spares-ref">#${escapeHtml(movement.logbook_ser || "")}</span>`;
  return escapeHtml(movement.reason || "Stock change");
}

function openSpares() {
  setSparesView(sparesView);
  if (!sparesLoaded) loadSpares();
  else renderSpares();
  loadSparesStock();
}

function setSparesView(view) {
  sparesView = view;
  sparesViewButtons.forEach(button => {
    const active = button.dataset.sparesView === view;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  sparesCatalogueView.hidden = view !== "catalogue";
  document.getElementById("spares-stock-view").hidden = view !== "stock";
  sparesConsumptionView.hidden = view !== "consumption";
  // The summary cards and filters belong to the parts lists, not to Consumption.
  document.getElementById("spares-kpis").hidden = view === "consumption";
  document.getElementById("spares-filters").hidden = view === "consumption";
  renderSparesNotice();
  if (view === "consumption" && !consumptionLoaded) loadConsumptionAnalytics();
  else if (view === "consumption") renderConsumption();
  else if (sparesLoaded) renderSpares();
}

sparesViewButtons.forEach(button => button.addEventListener("click", () => setSparesView(button.dataset.sparesView)));

async function loadSpares() {
  sparesGrid.innerHTML = '<div class="wp-empty">Loading approved spare-part requirements...</div>';
  const token = currentUser?.token;
  try {
    const response = await fetch(API_BASE + "/reference/spares");
    const data = await response.json();
    if (!response.ok || !data.success) throw new Error(data.message || "Could not load spare parts");
    if (!token || currentUser?.token !== token) return;
    sparesDataCache = Array.isArray(data.items) ? data.items : []; sparesLoaded = true;
    buildSparesFilters(); renderSpares();
    const imported = await getImportedPresentation(["spares"]);
    if (!token || currentUser?.token !== token) return;
    sparesDataCache = [...(Array.isArray(data.items) ? data.items : []), ...imported.spares];
    sparesLoaded = true;
    buildSparesFilters();
    renderSpares();
  } catch (error) {
    sparesGrid.innerHTML = `<div class="wp-empty"><b>Spare parts could not be loaded.</b>${escapeHtml(error.message)}</div>`;
  }
}

async function loadSparesStock() {
  try {
    const response = await fetch(API_BASE + "/spares/stock?limit=10", { headers: authHeaders() });
    if (handleUnauthorized(response)) return;
    // An older server without the stock endpoints: say so instead of quietly
    // hiding stock and the Adjust buttons.
    if (response.status === 404) throw new Error("the NAVIKA server is running an older version. Restart NAVIKA, then reload this page");
    const data = await response.json();
    if (!response.ok || !data.success) throw new Error(data.detail || data.message || "Could not load stock");
    sparesStock = { ...data, loaded: true, error: "" };
  } catch (error) {
    sparesStock = { ...sparesStock, loaded: false, error: error.message };
  }
  renderSparesNotice();
  if (sparesLoaded && sparesView !== "consumption") {
    if (typeof indexedPages !== "undefined" && indexedPages.spares.data && sparesFilter.stock === "all") {
      indexedPages.spares.drawing = true;
      try { drawIndexedSpares(); } finally { indexedPages.spares.drawing = false; }
    } else renderSpares();
  }
}

function renderSparesNotice() {
  const notice = document.getElementById("spares-stock-notice");
  let text = "";
  if (sparesView !== "consumption") {
    if (sparesStock.error) text = `Stock could not be loaded: ${sparesStock.error}`;
    else if (sparesStock.loaded && !sparesStock.has_movements) {
      text = spareCanAdjust()
        ? "Stock has not been counted yet, so every part shows as out of stock. Use Adjust stock, then Set count, to record what is on hand."
        : "Stock has not been counted yet, so every part shows as out of stock. An administrator records the first count.";
    }
  }
  notice.hidden = !text;
  notice.innerHTML = text ? `<svg viewBox="0 0 24 24" aria-hidden="true">${SPARES_ICONS.warn}</svg><span>${escapeHtml(text)}</span>` : "";
}

function buildSparesFilters() {
  const sections = [...new Set(sparesDataCache.map(item => item.location).filter(Boolean))];
  sparesSectionSeg.innerHTML = [["all", "All parts"], ...sections.map(section => [section, section])]
    .map(([value, label]) => `<button type="button" data-spares-section="${escapeHtml(value)}" aria-pressed="${value === sparesFilter.section}" class="${value === sparesFilter.section ? "active" : ""}">${escapeHtml(label)}<i data-spares-count>0</i></button>`).join("");
  const locations = [...new Set(sparesDataCache.map(item => item.subsystem).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  sparesLocationFilter.innerHTML = '<option value="all" data-label="All locations">All locations</option>' + locations.map(location => `<option value="${escapeHtml(location)}" data-label="${escapeHtml(location)}">${escapeHtml(location)}</option>`).join("");
  sparesLocationFilter.value = locations.includes(sparesFilter.location) ? sparesFilter.location : "all";
}

// Writes "<base label> (<count>)" on each option. The text is always rebuilt
// from the option's fixed data-label, never from what is shown, so repeated
// renders cannot stack counts. ``counts.all`` is the total for "All …".
function setOptionCounts(select, counts) {
  [...select.options].forEach(option => {
    const text = `${option.dataset.label} (${counts[option.value] || 0})`;
    if (option.textContent !== text) option.textContent = text;
  });
}

// One part against the current filters; ``skip`` leaves one filter out, so a
// filter's own options can show how many parts each would give.
function spareMatches(item, skip = "") {
  const query = sparesFilter.query;
  return (skip === "section" || sparesFilter.section === "all" || item.location === sparesFilter.section)
    && (skip === "location" || sparesFilter.location === "all" || item.subsystem === sparesFilter.location)
    && (skip === "priority" || sparesFilter.priority === "all" || item.criticality === sparesFilter.priority)
    && (skip === "stock" || sparesFilter.stock === "all" || spareStatus(item) === sparesFilter.stock)
    && (!query || `${item.id} ${item.name} ${item.subsystem} ${item.category}`.toLowerCase().includes(query));
}
const sparesFiltered = () => filterLibrarySource("Spares", sparesDataCache, sparesGrid.id, renderSpares).filter(item => spareMatches(item));

function sparesTally(skip, keyOf) {
  const counts = { all: 0 };
  sparesDataCache.forEach(item => {
    if (!spareMatches(item, skip)) return;
    counts.all += 1;
    const key = keyOf(item);
    counts[key] = (counts[key] || 0) + 1;
  });
  return counts;
}

// Every filter shows how many parts it would give with the other filters as set.
function renderSparesFacets() {
  const sections = sparesTally("section", item => item.location);
  sparesSectionSeg.querySelectorAll("[data-spares-section]").forEach(button => {
    button.querySelector("[data-spares-count]").textContent = String(sections[button.dataset.sparesSection] || 0);
  });
  [[sparesLocationFilter, sparesTally("location", item => item.subsystem)],
   [sparesCriticalityFilter, sparesTally("priority", item => item.criticality)],
   [sparesStockFilter, sparesTally("stock", spareStatus)]].forEach(([select, counts]) => setOptionCounts(select, counts));
}

function renderSparesKpis() {
  // The cards count the parts that match the other filters (category, search,
  // location, priority), so they also answer "how many in this category?".
  const counts = sparesTally("stock", spareStatus);
  ["all", "in", "low", "out"].forEach(key => { document.getElementById(`spares-kpi-${key}`).textContent = String(counts[key] || 0); });
  const narrowed = sparesFilter.section !== "all" || sparesFilter.query || sparesFilter.location !== "all" || sparesFilter.priority !== "all";
  document.getElementById("spares-kpi-all-note").textContent = narrowed ? "Matching the filters" : "Every part in the catalogue";
  document.querySelectorAll("[data-spares-kpi]").forEach(card => card.setAttribute("aria-pressed", String(card.dataset.sparesKpi === sparesFilter.stock)));
}

// Page numbers for long lists (the catalogue has 200+ parts). Every page
// number is shown; very long lists keep the first, last and nearby pages.
function sparesPageCount(view, total) {
  const size = SPARES_PAGE_SIZE[view];
  const pages = size ? Math.max(1, Math.ceil(total / size)) : 1;
  sparesPages[view] = Math.min(Math.max(1, sparesPages[view]), pages);
  return pages;
}

function sparesPager(view, total) {
  const pages = sparesPageCount(view, total);
  const page = sparesPages[view];
  if (pages <= 1) return "";
  const numbers = [];
  for (let n = 1; n <= pages; n++) {
    if (pages <= 15 || n === 1 || n === pages || Math.abs(n - page) <= 2) numbers.push(n);
    else if (numbers[numbers.length - 1] !== "…") numbers.push("…");
  }
  const button = (n, label, extra = "") => `<button type="button" class="spares-page${extra}" data-spares-page="${n}" data-spares-pager="${view}" ${label}>`;
  return `<nav class="spares-pager" aria-label="Pages">
    ${button(page - 1, `aria-label="Previous page" ${page === 1 ? "disabled" : ""}`, " spares-page--nav")}<span aria-hidden="true">&lsaquo;</span> Previous</button>
    <label class="spares-page-jump">Page <select class="wp-select" data-spares-page-select="${view}" aria-label="Go to page">${Array.from({ length: pages }, (_, i) => `<option value="${i + 1}" ${i + 1 === page ? "selected" : ""}>${i + 1}</option>`).join("")}</select> of ${pages}</label>
    <span class="spares-page-numbers">${numbers.map(n => n === "…" ? '<span class="spares-page-gap" aria-hidden="true">…</span>' : `${button(n, `aria-label="Page ${n} of ${pages}" ${n === page ? 'aria-current="page"' : ""}`, n === page ? " is-current" : "")}${n}</button>`).join("")}</span>
    ${button(page + 1, `aria-label="Next page" ${page === pages ? "disabled" : ""}`, " spares-page--nav")}Next <span aria-hidden="true">&rsaquo;</span></button>
  </nav>`;
}

function sparesRange(view, total) {
  const size = SPARES_PAGE_SIZE[view];
  if (!total) return "No parts match";
  const first = size ? (sparesPages[view] - 1) * size + 1 : 1;
  const last = size ? Math.min(total, sparesPages[view] * size) : total;
  return `Showing <b>${first}–${last}</b> of <b>${total}</b> part${total === 1 ? "" : "s"}`;
}

function sparesPerPage(view) {
  return `<label class="spares-per-page">Per page<select class="wp-select" data-spares-per-page="${view}" aria-label="Parts per page">${SPARES_PAGE_CHOICES[view].map(n => `<option value="${n}" ${n === SPARES_PAGE_SIZE[view] ? "selected" : ""}>${n || "All"}</option>`).join("")}</select></label>`;
}

const sparesSlice = (view, items) => {
  if (typeof indexedPages !== "undefined" && indexedPages.spares.drawing) return items;
  const size = SPARES_PAGE_SIZE[view];
  return size ? items.slice((sparesPages[view] - 1) * size, sparesPages[view] * size) : items;
};

function renderSpares() {
  if (!sparesLoaded) return;
  renderSparesKpis();
  renderSparesFacets();
  const items = sparesFiltered();
  if (sparesView === "stock") return renderSparesStockTable(items);
  const pager = sparesPager("catalogue", items.length);
  const canAdjust = spareCanAdjust();
  sparesGrid.innerHTML = sparesSlice("catalogue", items).map(item => {
    const required = spareRequired(item);
    return `<article class="spares-card" role="button" tabindex="0" data-spares-part="${escapeHtml(item.id)}" aria-label="View details for ${escapeHtml(item.name)}" style="--sc:var(--sp-status-${spareStatus(item)})">
      <div class="spares-card-top">${sparePartTile(item)}<div class="spares-card-title"><h3>${escapeHtml(item.name || "Unnamed part")}</h3><span class="spares-id">${escapeHtml(item.id || "Not recorded")}</span><div class="spares-chips">${spareChip(item.location || "Approved part", item.location === "Critical onboard" ? "orange" : "green")}${sparePriorityChip(item)}${libraryBadge(item, "default")}</div></div></div>
      <div class="spares-stockbox"><div class="spares-stockbox-row"><b>${sparesStock.loaded ? spareStockOf(item) : "–"}<small>in stock</small></b>${sparesStock.loaded ? spareStatusChip(item) : ""}</div><div class="spares-bar"><i style="width:${spareStockPercent(item)}%"></i></div><div class="spares-need">${required !== null ? `Required quantity: ${required}` : "Required quantity not recorded"}</div></div>
      <div class="spares-card-foot"><span><b>For:</b> ${escapeHtml(item.subsystem || "General equipment")}</span>${canAdjust && !item.imported ? `<button type="button" class="spares-mini-btn" data-spares-adjust="${escapeHtml(item.id)}">Adjust stock</button>` : ""}</div>
    </article>`;
  }).join("") || '<div class="wp-empty spares-empty"><b>No parts found</b>Try a different search or filter.</div>';
  document.getElementById("spares-catalogue-head").innerHTML = `<p>${sparesRange("catalogue", items.length)}</p>${sparesPerPage("catalogue")}`;
  document.getElementById("spares-catalogue-foot").innerHTML = `${pager ? `<div class="spares-pager-bar"><p>${sparesRange("catalogue", items.length)}</p>${pager}</div>` : ""}<p class="spares-store-note">${sparesDataCache.length} approved parts in the catalogue. Confirm physical availability with the store before beginning work.</p>`;
}

function renderSparesStockTable(items) {
  const canAdjust = spareCanAdjust();
  document.getElementById("spares-stock-note").innerHTML = `Stock goes down by itself when a Logbook record with <b>Parts &amp; consumables</b> is saved as Completed. ${canAdjust ? "Administrators can also add stock or correct a count by hand." : "Only administrators can change stock."}`;
  const pager = sparesPager("stock", items.length);
  document.getElementById("spares-stock-body").innerHTML = sparesSlice("stock", items).map(item => {
    const required = spareRequired(item);
    const last = sparesStock.last_change?.[item.id];
    return `<tr data-spares-part="${escapeHtml(item.id)}">
      <td><div class="spares-cell">${sparePartTile(item, "spares-tile--sm")}<div><b>${escapeHtml(item.name)}</b><small>${escapeHtml(item.id)} &middot; ${escapeHtml(item.location || "")}</small>${libraryBadge(item, "default")}</div></div></td>
      <td>${required !== null ? required : '<span class="spares-muted">Not recorded</span>'}</td>
      <td><div class="spares-stockcell" style="--sc:var(--sp-status-${spareStatus(item)})"><b>${sparesStock.loaded ? spareStockOf(item) : "–"}</b><div class="spares-bar"><i style="width:${spareStockPercent(item)}%"></i></div></div></td>
      <td>${sparesStock.loaded ? spareStatusChip(item) : ""}</td>
      <td class="spares-muted spares-nowrap">${last ? escapeHtml(spareDate(last)) : "No changes yet"}</td>
      <td><div class="spares-row-actions">${canAdjust && !item.imported ? `<button type="button" class="spares-mini-btn" data-spares-adjust="${escapeHtml(item.id)}" aria-label="Adjust stock for ${escapeHtml(item.name)}">Adjust</button>` : ""}<button type="button" class="wp-ib" data-spares-view-part="${escapeHtml(item.id)}" aria-label="View ${escapeHtml(item.name)}"><svg viewBox="0 0 24 24">${SPARES_ICONS.eye}</svg></button></div></td>
    </tr>`;
  }).join("") || '<tr><td colspan="6"><div class="wp-empty"><b>No parts found</b>Try a different search or filter.</div></td></tr>';
  document.getElementById("spares-stock-count").innerHTML = sparesRange("stock", items.length);
  document.getElementById("spares-stock-pager").innerHTML = `${sparesPerPage("stock")}${pager}`;
  const byId = new Map(sparesDataCache.map(item => [String(item.id), item]));
  document.getElementById("spares-movements-body").innerHTML = (sparesStock.movements || []).map(movement => {
    const part = byId.get(String(movement.part_id));
    const detail = movement.type === "logbook" && Number(movement.delta) < 0 ? "" : movement.note;
    return `<tr>
      <td class="spares-nowrap">${escapeHtml(spareDate(movement.at))}</td>
      <td><b>${escapeHtml(part?.name || movement.part_name || movement.part_id)}</b><small class="spares-sub">${escapeHtml(movement.part_id)}</small></td>
      <td>${spareDelta(movement.delta)}</td>
      <td>${spareMovementTitle(movement)}${detail ? `<small class="spares-sub">${escapeHtml(detail)}</small>` : ""}${movement.warning ? `<small class="spares-sub spares-warn">${escapeHtml(movement.warning)}</small>` : ""}</td>
      <td>${escapeHtml(movement.by || "")}</td>
      <td><b>${Number(movement.stock_after) || 0}</b></td>
    </tr>`;
  }).join("") || '<tr><td colspan="6"><div class="wp-empty"><b>No stock changes yet</b>Changes from the Logbook and by administrators will appear here.</div></td></tr>';
}

// ---- Part details side panel
async function openSparePart(partId) {
  const item = sparesDataCache.find(part => String(part.id) === String(partId));
  if (!item) return;
  const body = document.getElementById("spares-part-body");
  const required = spareRequired(item);
  const details = Object.entries(item.details || {}).map(([label, value]) => `<div class="spares-wide"><small>${escapeHtml(label)}</small><span>${escapeHtml(value)}</span></div>`).join("");
  body.innerHTML = `
    <div class="wp-modal-head"><span class="wp-eyebrow">Part details</span><button type="button" class="wp-x" data-spares-close aria-label="Close">&times;</button></div>
    <div class="spares-drawer-head">${sparePartTile(item, "spares-tile--lg")}<div><h2 id="spares-part-title">${escapeHtml(item.name)}</h2><div class="spares-chips">${spareChip(item.location || "Approved part", item.location === "Critical onboard" ? "orange" : "green")}${sparePriorityChip(item)}${libraryBadge(item, "default")}</div></div></div>
    <div class="spares-stockbox spares-stockbox--lg" style="--sc:var(--sp-status-${spareStatus(item)})"><div class="spares-stockbox-row"><b>${sparesStock.loaded ? spareStockOf(item) : "–"}<small>in stock</small></b>${sparesStock.loaded ? spareStatusChip(item) : ""}</div><div class="spares-bar"><i style="width:${spareStockPercent(item)}%"></i></div><div class="spares-need">Required quantity: <b>${required !== null ? required : "Not recorded"}</b></div></div>
    <div class="spares-facts"><div><small>Part ID</small><span>${escapeHtml(item.id || "Not recorded")}</span></div><div><small>Subsystem</small><span>${escapeHtml(item.category || "Not recorded")}</span></div><div class="spares-wide"><small>Used for</small><span>${escapeHtml(item.subsystem || "General equipment")}</span></div>${details}</div>
    <div class="spares-history"><h4>Stock history</h4><div id="spares-part-history"><p class="spares-muted">Loading stock history...</p></div></div>
    ${spareCanAdjust() && !item.imported ? `<div class="spares-drawer-foot"><button type="button" class="wp-btn wp-btn--primary" data-spares-adjust="${escapeHtml(item.id)}">Adjust stock</button></div>` : `<div class="spares-lock"><svg viewBox="0 0 24 24" aria-hidden="true">${SPARES_ICONS.lock}</svg>Only administrators can change stock.</div>`}`;
  if (!sparesPartDialog.open) sparesPartDialog.showModal();
  body.querySelector(".wp-x").focus();
  const historyBox = document.getElementById("spares-part-history");
  if (item.imported) { historyBox.textContent = "Imported reference. Stock is tracked on its source ship."; return; }
  try {
    const response = await fetch(API_BASE + `/spares/stock/${encodeURIComponent(item.id)}/history`, { headers: authHeaders() });
    if (handleUnauthorized(response)) return;
    const data = await response.json();
    if (!response.ok || !data.success) throw new Error(data.detail || "Could not load stock history");
    const rows = data.movements || [];
    historyBox.innerHTML = rows.map(movement => `<div class="spares-history-row">${spareDelta(movement.delta)}<div><b>${spareMovementTitle(movement)}</b><small>${[movement.type === "logbook" ? "" : movement.note, spareDate(movement.at), movement.by].filter(Boolean).map(escapeHtml).join(" · ")}</small>${movement.warning ? `<small class="spares-warn">${escapeHtml(movement.warning)}</small>` : ""}</div><em>Stock ${Number(movement.stock_after) || 0}</em></div>`).join("")
      || '<p class="spares-muted">No stock changes recorded yet.</p>';
  } catch (error) {
    historyBox.innerHTML = `<p class="spares-muted">${escapeHtml(error.message)}</p>`;
  }
}

// ---- Adjust stock popup (administrators only; the server enforces this too)
function openSpareAdjust(partId) {
  const item = sparesDataCache.find(part => String(part.id) === String(partId));
  if (!item || item.imported || !spareCanAdjust()) return;
  if (sparesPartDialog.open) sparesPartDialog.close();
  sparesAdjustState = { part: item, mode: "add", busy: false };
  document.getElementById("spares-adjust-title").textContent = item.name;
  const required = spareRequired(item);
  document.getElementById("spares-adjust-meta").innerHTML = `${escapeHtml(item.id)} &middot; Current stock: <b>${spareStockOf(item)}</b>${required !== null ? ` &middot; Required: ${required}` : ""}`;
  document.getElementById("spares-adjust-note").value = "";
  document.getElementById("spares-adjust-message").textContent = "";
  sparesAdjustQty.value = "1";
  setSpareAdjustMode("add");
  sparesAdjustDialog.showModal();
  sparesAdjustQty.focus();
}

function setSpareAdjustMode(mode) {
  sparesAdjustState.mode = mode;
  document.querySelectorAll("[data-spares-mode]").forEach(button => {
    const active = button.dataset.sparesMode === mode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-checked", String(active));
  });
  document.getElementById("spares-adjust-qty-label").textContent = mode === "set" ? "New stock count" : "Quantity";
  if (mode === "set") sparesAdjustQty.value = String(spareStockOf(sparesAdjustState.part));
  else if (!(Number(sparesAdjustQty.value) >= 1)) sparesAdjustQty.value = "1";
  sparesAdjustQty.min = mode === "set" ? "0" : "1";
  const reasons = sparesStock.reasons?.[mode] || ["Other"];
  document.getElementById("spares-adjust-reason").innerHTML = reasons.map(reason => `<option>${escapeHtml(reason)}</option>`).join("");
  updateSpareAdjustPreview();
}

function spareAdjustOutcome() {
  const { part, mode } = sparesAdjustState;
  const current = spareStockOf(part);
  const raw = sparesAdjustQty.value.trim();
  const n = /^\d+$/.test(raw) ? Number(raw) : NaN;
  const next = mode === "add" ? current + n : mode === "remove" ? current - n : n;
  const ok = Number.isInteger(n) && (mode === "set" ? n >= 0 : n >= 1) && next >= 0 && !(mode === "set" && next === current);
  return { n, next, ok, current };
}

function updateSpareAdjustPreview() {
  const { part, mode } = sparesAdjustState;
  const { n, next, ok, current } = spareAdjustOutcome();
  const required = spareRequired(part);
  let text = "New stock level", tone = "";
  if (!Number.isInteger(n) || (mode !== "set" && n < 1)) { text = "Enter a quantity"; tone = "bad"; }
  else if (next < 0) { text = `You cannot remove more than the stock on hand (${current})`; tone = "bad"; }
  else if (mode === "set" && next === current) { text = "This is the current count"; tone = "bad"; }
  else if (next === 0) { text = "This will leave none in stock"; tone = "warn"; }
  else if (required !== null && next < required) { text = "Stock will be below the required quantity"; tone = "warn"; }
  const preview = document.getElementById("spares-adjust-preview");
  preview.className = `spares-preview${tone ? ` spares-preview--${tone}` : ""}`;
  preview.innerHTML = `<span>${escapeHtml(text)}</span><b>${ok ? next : "–"}</b>`;
  sparesAdjustSave.disabled = !ok || sparesAdjustState.busy;
}

async function saveSpareAdjust(event) {
  event.preventDefault();
  const { part, mode, busy } = sparesAdjustState;
  const { n, ok } = spareAdjustOutcome();
  if (!ok || busy) return;
  const message = document.getElementById("spares-adjust-message");
  sparesAdjustState.busy = true;
  sparesAdjustSave.disabled = true;
  sparesAdjustSave.textContent = "Saving...";
  message.textContent = "";
  try {
    const response = await fetch(API_BASE + `/spares/stock/${encodeURIComponent(part.id)}/adjust`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ mode, quantity: n, reason: document.getElementById("spares-adjust-reason").value, note: document.getElementById("spares-adjust-note").value.trim() }),
    });
    if (handleUnauthorized(response)) return;
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.success) throw new Error(data.detail || data.message || "Could not update the stock");
    sparesStock.stock[part.id] = data.stock;
    sparesAdjustState.busy = false;
    sparesAdjustDialog.close();
    showPageToast(`Stock updated: ${data.stock} in stock`);
    await loadSparesStock();
  } catch (error) {
    message.className = "auth-message error";
    message.textContent = error.message;
  } finally {
    sparesAdjustState.busy = false;
    sparesAdjustSave.textContent = "Save";
    if (sparesAdjustDialog.open) updateSpareAdjustPreview();
  }
}

// ---- Consumption (rolled up from Logbook parts and NAVIKA's recommendations)
async function loadConsumptionAnalytics() {
  consumptionSummary.innerHTML = "Loading usage data…";
  consumptionTableBody.innerHTML = "";
  consumptionSubsystemGrid.innerHTML = "";
  try {
    const response = await fetch(API_BASE + "/reference/spares/analytics");
    const data = await response.json();
    if (!response.ok || !data.success) throw new Error(data.message || "Could not load consumption data");
    consumptionDataCache = data;
    consumptionLoaded = true;
    renderConsumption();
  } catch (error) {
    consumptionSummary.innerHTML = `<b>–</b><small>Consumption data could not be loaded. ${escapeHtml(error.message)}</small>`;
  }
}

function renderConsumption() {
  const byPart = Array.isArray(consumptionDataCache?.by_part) ? consumptionDataCache.by_part : [];
  const bySubsystem = Array.isArray(consumptionDataCache?.by_subsystem) ? consumptionDataCache.by_subsystem : [];
  const totalUsed = byPart.reduce((sum, row) => sum + (Number(row.times_used) || 0), 0);
  const catalogue = new Map(sparesDataCache.map(item => [String(item.id).toLowerCase(), item]));

  consumptionSummary.innerHTML = `<b>${totalUsed}</b><small>part${totalUsed === 1 ? "" : "s"} used across recorded work<br>${byPart.length} distinct part${byPart.length === 1 ? "" : "s"} tracked</small>`;

  consumptionTableBody.innerHTML = byPart.map(row => {
    const item = catalogue.get(String(row.part_id || "").toLowerCase()) || { name: row.name };
    return `<tr>
      <td><div class="spares-cell">${sparePartTile(item, "spares-tile--sm")}<div><b>${escapeHtml(row.name || row.part_id || "Unnamed part")}</b>${row.part_id ? `<small>${escapeHtml(row.part_id)}</small>` : ""}</div></div></td>
      <td><b>${Number(row.times_used) || 0}</b></td>
      <td>${Number(row.total_quantity) || 0}</td>
      <td>${Number(row.times_recommended) || 0}</td>
      <td class="spares-muted">${(row.subsystems || []).map(s => escapeHtml(s)).join(", ") || "—"}</td>
      <td>${(row.defect_sers || []).map(ser => `<span class="spares-ref">#${escapeHtml(ser)}</span>`).join(", ") || '<span class="spares-muted">None yet</span>'}</td>
    </tr>`;
  }).join("") || '<tr><td colspan="6"><div class="wp-empty"><b>No spares usage has been recorded yet.</b>Parts recorded in the Logbook will appear here.</div></td></tr>';

  consumptionSubsystemGrid.innerHTML = bySubsystem.map(row => `
    <article class="spares-system-card">
      <b>${escapeHtml(row.subsystem || "Unclassified")}</b>
      <small>${Number(row.total_parts_used) || 0} part use${Number(row.total_parts_used) === 1 ? "" : "s"} &middot; ${Number(row.defect_count) || 0} record${Number(row.defect_count) === 1 ? "" : "s"}</small>
      <p>${(row.top_parts || []).map(part => `${escapeHtml(part.name)} (${Number(part.times_used) || 0})`).join("<br>") || '<span class="spares-muted">No parts recorded yet</span>'}</p>
    </article>
  `).join("");
}

// ---- Controls
sparesSectionSeg.addEventListener("click", event => {
  const button = event.target.closest("[data-spares-section]");
  if (!button) return;
  sparesFilter.section = button.dataset.sparesSection;
  sparesSectionSeg.querySelectorAll("button").forEach(item => {
    item.classList.toggle("active", item === button);
    item.setAttribute("aria-pressed", String(item === button));
  });
  sparesPages.catalogue = sparesPages.stock = 1;
  renderSpares();
});
sparesSearch.addEventListener("input", () => { sparesFilter.query = sparesSearch.value.trim().toLowerCase(); sparesPages.catalogue = sparesPages.stock = 1; renderSpares(); });
[[sparesLocationFilter, "location"], [sparesCriticalityFilter, "priority"], [sparesStockFilter, "stock"]].forEach(([control, key]) => control.addEventListener("change", () => {
  sparesFilter[key] = control.value;
  sparesPages.catalogue = sparesPages.stock = 1;
  renderSpares();
}));
document.getElementById("spares-kpis").addEventListener("click", event => {
  const card = event.target.closest("[data-spares-kpi]");
  if (!card) return;
  sparesFilter.stock = card.dataset.sparesKpi;
  sparesStockFilter.value = sparesFilter.stock;
  sparesPages.catalogue = sparesPages.stock = 1;
  renderSpares();
});
sparesScreen.addEventListener("change", event => {
  const jump = event.target.closest("[data-spares-page-select]");
  if (jump) {
    sparesPages[jump.dataset.sparesPageSelect] = Number(jump.value);
    renderSpares();
    document.querySelector(`[data-spares-page-select="${jump.dataset.sparesPageSelect}"]`)?.focus();
    return;
  }
  const select = event.target.closest("[data-spares-per-page]");
  if (!select) return;
  SPARES_PAGE_SIZE[select.dataset.sparesPerPage] = Number(select.value);
  sparesPages[select.dataset.sparesPerPage] = 1;
  renderSpares();
});
// One delegated handler for cards, table rows, View, Adjust and page buttons.
sparesScreen.addEventListener("click", event => {
  const pageButton = event.target.closest("[data-spares-page]");
  if (pageButton) {
    sparesPages[pageButton.dataset.sparesPager] = Number(pageButton.dataset.sparesPage);
    renderSpares();
    (pageButton.dataset.sparesPager === "stock" ? document.getElementById("spares-stock-view") : sparesGrid).scrollIntoView({ block: "start", behavior: "smooth" });
    return;
  }
  const adjust = event.target.closest("[data-spares-adjust]");
  if (adjust) return openSpareAdjust(adjust.dataset.sparesAdjust);
  const view = event.target.closest("[data-spares-view-part]");
  if (view) return void openSparePart(view.dataset.sparesViewPart);
  const part = event.target.closest("[data-spares-part]");
  if (part && !event.target.closest("dialog")) void openSparePart(part.dataset.sparesPart);
});
sparesGrid.addEventListener("keydown", event => {
  const card = event.target.closest(".spares-card");
  if (card && event.target === card && (event.key === "Enter" || event.key === " ")) {
    event.preventDefault();
    void openSparePart(card.dataset.sparesPart);
  }
});
[sparesPartDialog, sparesAdjustDialog].forEach(dialog => {
  dialog.addEventListener("click", event => { if (event.target.closest("[data-spares-close]") && !sparesAdjustState.busy) dialog.close(); });
  // A click on the dimmed area outside closes it; Escape is the browser's.
  dialog.addEventListener("mousedown", event => { if (event.target === dialog && !sparesAdjustState.busy) dialog.close(); });
  dialog.addEventListener("cancel", event => { if (sparesAdjustState.busy) event.preventDefault(); });
});
document.querySelectorAll("[data-spares-mode]").forEach(button => button.addEventListener("click", () => setSpareAdjustMode(button.dataset.sparesMode)));
sparesAdjustQty.addEventListener("input", updateSpareAdjustPreview);
document.getElementById("spares-adjust-less").addEventListener("click", () => { sparesAdjustQty.value = String(Math.max(0, (Number(sparesAdjustQty.value) || 0) - 1)); updateSpareAdjustPreview(); });
document.getElementById("spares-adjust-more").addEventListener("click", () => { sparesAdjustQty.value = String((Number(sparesAdjustQty.value) || 0) + 1); updateSpareAdjustPreview(); });
sparesAdjustForm.addEventListener("submit", saveSpareAdjust);

async function openDefectHistory() {
  await loadDefectHistory();
}

async function loadDefectHistory() {
  defectHistoryList.innerHTML = '<div class="work-reference-empty">Loading maintenance history...</div>';
  try {
    const params = new URLSearchParams({ search: defectHistorySearch.value.trim(), status: defectHistoryFilter.value });
    const response = await fetch(API_BASE + "/defect-history?" + params.toString());
    const data = await response.json();
    if (!response.ok || !data.success) throw new Error(data.message || "Could not load defect history");
    renderDefectHistory(data);
  } catch (error) {
    defectHistorySummary.innerHTML = "";
    defectHistoryList.innerHTML = `<div class="work-reference-empty"><strong>Defect history could not be loaded.</strong><span>${escapeHtml(error.message)}</span></div>`;
  }
}

function renderDefectHistory(data) {
  const summary = data.summary || {};
  const trend = Array.isArray(data.trend) ? data.trend : [];
  const maximum = Math.max(1, ...trend.map(item => Number(item.count) || 0));
  defectHistorySummary.innerHTML = `
    <div class="defect-history-heading"><div><span>MAINTENANCE RECORDS</span><h2>Find earlier faults and repairs</h2><p>This view uses the same records as Maintenance Logbook. It does not create a separate defect database.</p></div></div>
    <div class="defect-history-metrics"><div><span>All records</span><strong>${Number(summary.total || 0)}</strong></div><div><span>Needs action</span><strong>${Number(summary.open || 0)}</strong></div><div><span>Completed</span><strong>${Number(summary.fixed || 0)}</strong></div><div><span>Repeated defects</span><strong>${Number(summary.repeat || 0)}</strong></div></div>
    <div class="defect-trend"><b>RECENT DEFECTS</b><div>${trend.map(item => `<span title="${escapeHtml(item.month)}: ${Number(item.count) || 0}"><i style="height:${Math.max(10, Math.round((Number(item.count) || 0) / maximum * 100))}%"></i><small>${escapeHtml(item.month.slice(5))}</small></span>`).join("") || '<em>No dated records yet</em>'}</div></div>`;
  const entries = Array.isArray(data.entries) ? data.entries : [];
  defectHistoryList.innerHTML = entries.map(entry => {
    const status = describeRecordStatus(entry);
    const statusClass = status.tone === "completed" ? "fixed" : status.tone;
    return `
    <article class="defect-history-card">
      <div class="defect-history-card-top"><span>RECORD #${escapeHtml(entry.ser || "—")}</span>${entry.source === "historical_import" ? '<b class="defect-status defect-status--reported">HISTORICAL</b>' : ""}<time>${escapeHtml(entry.date_occurred || "Date not recorded")}</time><b class="defect-status defect-status--${statusClass}">${status.label.toUpperCase()}</b></div>
      <h2>${escapeHtml(entry.defect || "Unnamed defect")}${entry.is_repeat ? '<small>REPEATED</small>' : ""}</h2>
      <div class="defect-history-details"><div><b>CAUSE</b><p>${escapeHtml(entry.cause || "Not recorded")}</p></div><div><b>ACTION TAKEN</b><p>${escapeHtml(entry.action_taken || "Not recorded")}</p></div></div>
      <footer><span><b>PARTS USED:</b> ${escapeHtml(entry.spares_used || "None recorded")}</span><span><b>WORKED BY:</b> ${escapeHtml(entry.undertaken_by || "Not recorded")}</span></footer>
    </article>
  `;
  }).join("") || '<div class="work-reference-empty"><strong>No matching defect records.</strong><span>Try a different search or filter.</span></div>';
}

defectHistorySearch?.addEventListener("input", () => {
  clearTimeout(defectHistoryDebounce);
  defectHistoryDebounce = setTimeout(loadDefectHistory, 250);
});
defectHistoryFilter?.addEventListener("change", loadDefectHistory);
defectHistoryOpenLogbook?.addEventListener("click", () => { showScreen("logbook"); openLogbook(); });

// ==================== SUBSYSTEM WALKTHROUGH ====================

let subsystemListLoaded = false;
let currentSubsystemData = null;
let subsystemPickerItems = [];
let subsystemSearchQuery = "";
// Guide state: the open tab and the chosen maintenance interval.
let subsystemGuideTab = "specs";
let subsystemGuideInterval = null;

// Five left-to-right learning stages derived from the approved power, interface and signal
// charts. Each machine sits in its stage's column (phase) and one of three rows; connectors
// are computed from each machine's actual rendered box, so the grid can reflow freely.
const RADAR_MAP_NODES = {
  AAG:  { row: 1, phase: 3, area: "above", friendly: "Transmits and receives", role: "Turns electrical signals into radar waves and receives echoes from objects." },
  ADPG: { row: 3, phase: 2, area: "below", friendly: "Keeps the antenna dry", role: "Supplies dry, pressurised air that protects the above-deck antenna equipment." },
  TCU:  { row: 3, phase: 3, area: "below", friendly: "Turns the antenna", role: "Controls antenna rotation and reports its position back to the radar." },
  DAVC: { row: 3, phase: 5, area: "below", friendly: "Shares compatible video", role: "Converts digital radar video for displays that require analogue signals." },

  // Below-deck power, support, processing and operator equipment.
  PAU:  { row: 1, phase: 1, area: "below", friendly: "Adapts ship power", role: "Converts the ship supply into the power levels required by the radar." },
  UPS:  { row: 3, phase: 1, area: "below", friendly: "Keeps critical power steady", role: "Maintains regulated power for the processing racks and console during interruptions." },
  EMCU: { row: 1, phase: 2, area: "below", friendly: "Watches the environment", role: "Monitors temperature, humidity and hazards and can request an automatic disconnect." },
  EDR:  { row: 2, phase: 2, area: "below", friendly: "Distributes protected power", role: "Receives conditioned supplies and safely distributes them across the radar." },
  PCR:  { row: 1, phase: 4, area: "below", friendly: "Creates and receives signals", role: "Generates transmit signals, receives echoes and performs initial radar processing." },
  CPR:  { row: 3, phase: 4, area: "below", friendly: "Builds plots and tracks", role: "Turns processed detections into the radar picture and system tracks." },
  EC:   { row: 1, phase: 5, area: "below", friendly: "Shows the radar picture", role: "Lets the operator monitor, control and maintain the radar system." },
};

// Who talks to whom, and about what — read directly off the 3D-ASR engineering diagrams
// (Frontispiece, Power Supply Diagram, Ship System Interface). This is the single source of
// truth for the connector lines; positions above can move freely without breaking it.
// Re-verified against the 3D-ASR engineering diagrams (Frontispiece, Power Supply Diagram,
// Ship System Interface Internal — see data/Processed_Dataset/.../COMPLETE RADAR IMAGES).
// The Ship System Interface (Internal) diagram carries explicit wire numbers and port labels
// (e.g. EDR J08 "To EMCU" / W125; TCU J08/J09 "Encoder 2/1 PCR" / W36/W34; the LAN_COMM_TCU_1/2
// and "LAN (ADPG)" drops off CPR's switch-router) and is the authority used below wherever it
// disagrees with the more stylised Frontispiece.
// Every edge carries a short `label` — what actually travels on that wire —
// shown in a small tooltip on hover, and automatically beside each wire the
// WATCH RADAR JOURNEY playhead lights up, so "why does this arrow go from
// this machine to that one" has an answer instead of just a moving line.
const RADAR_MAP_EDGES = [
  // Simple first-time-user journey. Technical tabs reveal the complete relationships.
  { from: "PAU", to: "EDR", flow: "story", label: "Ship power feeds the Energy Distribution Rack." },
  { from: "UPS", to: "EDR", flow: "story", label: "Battery-backed power feeds the Energy Distribution Rack." },
  { from: "EDR", to: "AAG", flow: "story", label: "Distributed power reaches the antenna array." },
  { from: "ADPG", to: "AAG", flow: "story", label: "Dry, pressurised air protects the antenna from moisture." },
  { from: "EDR", to: "EMCU", flow: "story", bidirectional: true, label: "Power out to EMCU; environment status and disconnect alerts come back." },  // EDR J08 "To EMCU" power out; EMCU's status returns on the same power-and-status pair
  { from: "TCU", to: "AAG", flow: "story", bidirectional: true, label: "Drives the antenna's turning motors; turning status reported back." },
  { from: "AAG", to: "PCR", flow: "story", bidirectional: true, label: "Radar transmit signal goes out; received echoes come back." },
  { from: "PCR", to: "CPR", flow: "story", label: "Processed radar data moves to the central processor." },
  { from: "CPR", to: "EC", flow: "story", label: "Tracks and the radar picture reach the operator console." },
  { from: "CPR", to: "DAVC", flow: "story", label: "Digital radar video is sent to the display converter." },
  // Radar signal and data — the arrows marked bidirectional are genuinely two-way on the
  // real wiring (command/signal one way, status/echo/feedback the other), not a simplification.
  { from: "PCR", to: "AAG", flow: "signal", bidirectional: true, label: "TX/test RF signal out; received Σ/ΔAz/ΔEl/SLB echo comes back." },  // PCR's COMM_AAG_*/CHANNEL RX-TX ports
  { from: "TCU", to: "PCR", flow: "signal", label: "Shaft-encoder position and turning status, for pointing/beamforming sync." },  // wired straight into PCR (W34/W35/W36)
  { from: "CPR", to: "TCU", flow: "signal", bidirectional: true, label: "Turning-speed command out over LAN; turning-unit health/status back." },  // redundant LAN_COMM_TCU_1/2 pair
  { from: "CPR", to: "ADPG", flow: "signal", bidirectional: true, label: "Dryer/compressor status and control, over ADPG's own LAN drop." },  // off CPR's switch-router
  { from: "TCU", to: "AAG", flow: "signal", bidirectional: true, label: "Drives the pedestal motors; turning-sensor/antenna status back." },
  { from: "PCR", to: "CPR", flow: "signal", label: "Radar data reports to the central processor." },
  { from: "CPR", to: "EC", flow: "signal", label: "Tracks and the radar picture, to the operator console." },
  { from: "CPR", to: "DAVC", flow: "signal", label: "Digital raw radar video to the display converter." },

  // Electrical power
  { from: "PAU", to: "EDR", flow: "power", label: "3-phase ship supply feeds the Energy Distribution Rack." },
  { from: "UPS", to: "EDR", flow: "power", label: "Battery-backed 230 VAC supply feeds the Energy Distribution Rack." },
  { from: "EDR", to: "AAG", flow: "power", label: "Power for the antenna array." },
  { from: "EDR", to: "TCU", flow: "power", label: "Power for the turning control unit." },
  { from: "EDR", to: "EMCU", flow: "power", label: "Power for the environment monitor." },  // EDR J08 "To EMCU", wire W125
  { from: "EDR", to: "PCR", flow: "power", label: "Power for signal generation and processing." },
  { from: "EDR", to: "CPR", flow: "power", label: "Power for the central processor rack." },
  { from: "EDR", to: "EC", flow: "power", label: "Power for the operator console." },
  { from: "EDR", to: "DAVC", flow: "power", label: "Power for the display converter." },  // "DAVC Power" tap off the same EDR rail

  // Protection and monitoring
  { from: "ADPG", to: "AAG", flow: "protect", label: "Dry, pressurised air via the 6 m air pipe." },
  { from: "EMCU", to: "EDR", flow: "protect", bidirectional: true, label: "Environment status; can trigger an automatic disconnect." },  // EDR J08/EMCU: "To/From EDR Power & Status Signal"
];

let radarMapDetails = new Map();
let radarMapDetailsLoaded = false;
let radarMapStoryToken = 0;
// The wires WATCH RADAR JOURNEY currently has lit up. Kept as state (not just
// computed inline) so layoutRadarFlowLines() — which fully regenerates every
// path whenever the diagram resizes — can re-apply it afterwards; otherwise a
// resize mid-journey silently drops the highlight and its tooltip until the
// next step, which read as "the arrow sometimes doesn't show up".
let radarStoryActiveEdgeKeys = new Set();

function radarDimensionSummary(specifications = {}) {
  const dimensions = specifications.dimensions || specifications.dimensions_with_canopy || specifications.dimensions_without_canopy;
  if (!dimensions || typeof dimensions !== "object") return "See full guide";
  const values = [
    ["length_mm", "L"], ["width_mm", "W"], ["depth_mm", "D"], ["height_mm", "H"],
  ].filter(([key]) => dimensions[key] !== undefined && dimensions[key] !== null)
    .map(([key, label]) => `${label} ${dimensions[key]} mm`);
  return values.length ? values.join(" · ") : "See full guide";
}

function radarMaintenanceCount(subsystem = {}) {
  return Object.values(subsystem.maintenance_tasks || {}).reduce((total, tasks) => total + (Array.isArray(tasks) ? tasks.length : 0), 0);
}

// Highlights the machine WATCH RADAR JOURNEY is currently on (empty code clears it).
function focusRadarMapNode(code = "") {
  document.getElementById("radar-visual-stage")?.querySelectorAll("[data-radar-node]")
    .forEach(node => node.classList.toggle("is-focused", Boolean(code) && node.dataset.radarNode === code));
}

// Read-only diagram: the subsystem cards above it open each guide, so a machine here is
// a plain block (model + name), not a button. The 3D model is painted by the shared grid
// canvas (radar-map-viewer) into each block's .radar-3d-mount rectangle.
function renderRadarVisualMap() {
  const layer = document.getElementById("radar-map-node-layer");
  if (!layer) return;
  const source = subsystemPickerItems.filter(item => RADAR_MAP_NODES[String(item.code || "").toUpperCase()]);
  layer.innerHTML = source.map(item => {
    const code = String(item.code || "").toUpperCase();
    const config = RADAR_MAP_NODES[code];
    return `<div class="radar-3d-node" role="listitem" data-radar-node="${escapeHtml(code)}" style="grid-column:${config.phase};grid-row:${config.row + 1}">
      <span class="radar-3d-mount" data-radar-3d="${escapeHtml(code)}" aria-hidden="true"><span class="radar-3d-placeholder">Loading 3D model…</span></span>
      <span class="radar-node-caption"><b>${escapeHtml(code)}</b><small>${escapeHtml(item.full_name || code)}</small></span>
    </div>`;
  }).join("") || `<div class="radar-map-loading">No approved radar systems are available.</div>`;

  // NOT mount.dataset.radar3d — "data-radar-3d" doesn't camelCase to "radar3d" (the HTML
  // spec's dataset conversion only merges a hyphen into the next segment when what follows
  // is a lowercase letter; "3" isn't one, so the hyphen survives as dataset["radar-3d"]).
  // getAttribute sidesteps that ambiguity entirely.
  const gridEntries = Array.from(layer.querySelectorAll("[data-radar-3d]"))
    .map(mount => ({ code: mount.getAttribute("data-radar-3d"), mount }));
  window.RadarMapViewer?.initGrid(gridEntries);

  scheduleRadarFlowLayout();
}

// ---- Connector geometry -------------------------------------------------------------
// The lines between cards are computed from each card's real on-screen box (not hand-drawn
// coordinates), so an arrow always starts/ends exactly on a card's edge and always matches
// the current layout — at any window size, and however the cards above get repositioned.

function radarBoxAnchor(box, towardX, towardY) {
  // Point where the ray from this box's center toward (towardX, towardY) crosses its edge.
  const dx = towardX - box.cx;
  const dy = towardY - box.cy;
  if (!dx && !dy) return { x: box.cx, y: box.cy };
  const scaleX = dx ? Math.abs(box.hw / dx) : Infinity;
  const scaleY = dy ? Math.abs(box.hh / dy) : Infinity;
  const scale = Math.min(scaleX, scaleY);
  return { x: box.cx + dx * scale, y: box.cy + dy * scale };
}

function radarMovePointToward(point, towardX, towardY, distance) {
  const dx = towardX - point.x;
  const dy = towardY - point.y;
  const length = Math.hypot(dx, dy) || 1;
  return { x: point.x + (dx / length) * distance, y: point.y + (dy / length) * distance };
}

function radarPointSegmentDistance(px, py, x1, y1, x2, y2) {
  const dx = x2 - x1, dy = y2 - y1;
  const lenSq = dx * dx + dy * dy || 1;
  const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / lenSq));
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
}

function radarEdgeObstacles(start, end, a, b, boxes) {
  // Any other card whose center sits close enough to the straight line to visually block it.
  const hits = [];
  boxes.forEach(box => {
    if (box === a || box === b) return;
    const dist = radarPointSegmentDistance(box.cx, box.cy, start.x, start.y, end.x, end.y);
    if (dist < Math.min(box.hw, box.hh) + 12) hits.push(box);
  });
  return hits;
}

function radarEdgePathD(start, end, obstacles) {
  const dx = end.x - start.x, dy = end.y - start.y;
  const len = Math.hypot(dx, dy) || 1;
  const ux = dx / len, uy = dy / len;
  const nx = -uy, ny = ux; // unit normal, for bowing the curve sideways
  let bow;
  if (obstacles.length) {
    // Bow away from whichever side the blocking card(s) sit on, clearing the biggest one
    // and pushing a little further out for each extra card the line would otherwise cross.
    let sign = 0, need = 0;
    obstacles.forEach(box => {
      const side = (box.cx - start.x) * nx + (box.cy - start.y) * ny;
      sign += side >= 0 ? -1 : 1;
      need = Math.max(need, Math.max(box.hw, box.hh) + 22);
    });
    bow = (sign < 0 ? -1 : 1) * (need + (obstacles.length - 1) * 20);
  } else {
    // No obstacle: keep a small flowing curve rather than a ruler-straight line.
    bow = (Math.abs(dy) >= Math.abs(dx) ? 1 : -1) * Math.min(30, len * 0.1);
  }
  const c1x = start.x + ux * len * 0.28 + nx * bow, c1y = start.y + uy * len * 0.28 + ny * bow;
  const c2x = start.x + ux * len * 0.72 + nx * bow, c2y = start.y + uy * len * 0.72 + ny * bow;
  const f = n => n.toFixed(1);
  return `M${f(start.x)} ${f(start.y)} C${f(c1x)} ${f(c1y)} ${f(c2x)} ${f(c2y)} ${f(end.x)} ${f(end.y)}`;
}

let radarFlowLayoutFrame = null;
function scheduleRadarFlowLayout() {
  if (radarFlowLayoutFrame) return;
  radarFlowLayoutFrame = requestAnimationFrame(() => {
    radarFlowLayoutFrame = null;
    layoutRadarFlowLines();
  });
}

function layoutRadarFlowLines() {
  const stage = document.getElementById("radar-visual-stage");
  const group = document.getElementById("radar-flow-lines");
  const svg = stage?.querySelector(".radar-flow-svg");
  if (!stage || !group || !svg) return;
  const stageRect = stage.getBoundingClientRect();
  if (!stageRect.width || !stageRect.height) return;
  svg.setAttribute("viewBox", `0 0 ${stageRect.width.toFixed(1)} ${stageRect.height.toFixed(1)}`);
  window.RadarMapViewer?.refreshGrid(); // repaint each card's 3D model at its current on-screen rect

  const boxes = new Map();
  // Height spans model + name (so a vertical connector never crosses a caption); width is
  // the model frame only, so connectors between neighbouring lanes keep a visible length
  // while the names below can use the whole lane.
  stage.querySelectorAll("[data-radar-node]").forEach(node => {
    const r = node.getBoundingClientRect();
    const frame = node.querySelector(".radar-3d-mount")?.getBoundingClientRect() || r;
    if (!r.width || !r.height) return;
    boxes.set(node.dataset.radarNode, {
      cx: frame.left - stageRect.left + frame.width / 2,
      cy: r.top - stageRect.top + r.height / 2,
      hw: frame.width / 2,
      hh: r.height / 2,
    });
  });
  if (!boxes.size) { group.innerHTML = ""; return; }

  group.innerHTML = RADAR_MAP_EDGES.map(edge => {
    const a = boxes.get(edge.from), b = boxes.get(edge.to);
    if (!a || !b) return "";
    // Keep a clean gap around both machines. The arrowhead is now attached to a visible
    // connector segment instead of being hidden behind the model or its name.
    const start = radarMovePointToward(radarBoxAnchor(a, b.cx, b.cy), b.cx, b.cy, 10);
    const end = radarMovePointToward(radarBoxAnchor(b, a.cx, a.cy), a.cx, a.cy, 16);
    if (Math.hypot(end.x - start.x, end.y - start.y) < 28) return "";
    const obstacles = radarEdgeObstacles(start, end, a, b, boxes);
    const d = radarEdgePathD(start, end, obstacles);
    const startMarker = edge.bidirectional ? ` marker-start="url(#radar-arrow-${edge.flow})"` : "";
    // A wide, invisible companion path underneath the thin visible line — the
    // real line is only 3-5px wide, far too fine a target to hover reliably;
    // this carries the actual hover/tap hit area (see setupRadarEdgeTooltips).
    const hit = `<path class="radar-flow-hit" data-flow="${edge.flow}" data-edge="${edge.from}-${edge.to}" d="${d}" fill="none" stroke="transparent" stroke-width="18"/>`;
    const visible = `<path class="radar-flow-line radar-flow-line--${edge.flow}" data-flow="${edge.flow}" data-edge="${edge.from}-${edge.to}" d="${d}" marker-end="url(#radar-arrow-${edge.flow})"${startMarker}/>`;
    return hit + visible;
  }).join("");
  // Regenerating every path above has no memory of which ones WATCH RADAR JOURNEY
  // had lit up — without this, any resize/relayout mid-journey (a card's model
  // finishing loading, a window resize, ...) silently drops the current wire's
  // highlight and tooltip until the next step fires.
  applyRadarStoryFlowState();
}

// ---- Edge tooltips: "why is this arrow going from one machine to another" -------------
// Two independent sources feed the same small floating card: hovering/tapping any wire
// (gated to whichever mode tab is current, matching the wires that are actually visible),
// and WATCH RADAR JOURNEY automatically calling out every wire the playhead just lit up —
// so the guided tour explains itself without the technician needing to hover anything.

function radarEdgeMidpoint(pathEl) {
  const len = pathEl.getTotalLength?.();
  if (!len) return null;
  return pathEl.getPointAtLength(len / 2);
}

// Keeps every tooltip's anchor point clear of the stage's own edges — the
// stage clips overflow, so an anchor too close to a border used to render the
// card partly (or entirely) cut off, another way "the arrow explanation
// wasn't showing up". Also nudges the anchor up off the wire itself: the
// card is drawn hanging from this point with a downward-pointing tail (see
// CSS), so raising the anchor keeps the whole card above the line and the
// equipment it's labelling instead of sitting on top of either.
function clampRadarTooltipAnchor(x, y) {
  const svg = document.querySelector("#radar-visual-stage .radar-flow-svg");
  const vb = svg?.viewBox?.baseVal;
  const w = vb?.width || 0, h = vb?.height || 0;
  const marginX = 105, marginY = 40, lift = 26;
  return {
    x: w ? Math.min(Math.max(x, marginX), w - marginX) : x,
    y: h ? Math.min(Math.max(y - lift, marginY), h - marginY) : y - lift,
  };
}

function findRadarEdge(edgeKey, flow) {
  return RADAR_MAP_EDGES.find(e => e.flow === flow && `${e.from}-${e.to}` === edgeKey);
}

// The one tooltip shown for manual hover/tap — a single reusable element,
// repositioned each time rather than a growing pool (only one thing is ever
// under the pointer at once).
function showRadarHoverEdgeTooltip(hitEl) {
  const edge = findRadarEdge(hitEl.dataset.edge, hitEl.dataset.flow);
  const mid = radarEdgeMidpoint(hitEl);
  const el = document.getElementById("radar-edge-hover-tooltip");
  if (!edge || !mid || !el) return;
  const pos = clampRadarTooltipAnchor(mid.x, mid.y);
  el.className = `radar-edge-tooltip radar-edge-hover-tooltip radar-edge-tooltip--${edge.flow}`;
  el.style.left = `${pos.x.toFixed(1)}px`;
  el.style.top = `${pos.y.toFixed(1)}px`;
  el.innerHTML = `<b>${escapeHtml(edge.from)} ${edge.bidirectional ? "&harr;" : "&rarr;"} ${escapeHtml(edge.to)}</b><span>${escapeHtml(edge.label || "")}</span>`;
  el.hidden = false;
}
function hideRadarHoverEdgeTooltip() {
  const el = document.getElementById("radar-edge-hover-tooltip");
  if (el) el.hidden = true;
}

function setupRadarEdgeTooltips() {
  const group = document.getElementById("radar-flow-lines");
  if (!group) return;
  group.addEventListener("pointerover", event => {
    const hit = event.target.closest(".radar-flow-hit");
    if (hit) showRadarHoverEdgeTooltip(hit);
  });
  group.addEventListener("pointerout", event => {
    if (event.target.closest(".radar-flow-hit")) hideRadarHoverEdgeTooltip();
  });
}
setupRadarEdgeTooltips();

// Every wire the WATCH RADAR JOURNEY playhead has just lit up. Several can be lit at
// once (arriving at EDR lights four), and floating cards for each piled up over one
// another and over the machine names. Instead each lit wire gets a small numbered
// marker beside its midpoint, and the explanations are listed, with the same numbers,
// in the strip above the diagram.
function radarEdgeMarkerPoint(pathEl) {
  const len = pathEl.getTotalLength?.();
  if (!len) return null;
  const mid = pathEl.getPointAtLength(len / 2);
  const a = pathEl.getPointAtLength(Math.max(0, len / 2 - 2));
  const b = pathEl.getPointAtLength(Math.min(len, len / 2 + 2));
  const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1;
  // Beside the wire (perpendicular offset), so a short wire's arrowheads stay visible.
  return { x: mid.x - (dy / d) * 15, y: mid.y + (dx / d) * 15 };
}

function renderRadarStoryEdgeTooltips(activeEdgeKeys) {
  const layer = document.getElementById("radar-edge-story-tooltips");
  const group = document.getElementById("radar-flow-lines");
  const list = document.getElementById("radar-story-connections");
  if (!layer || !group) return;
  const items = Array.from(activeEdgeKeys).map(key => {
    const edge = findRadarEdge(key, "story");
    const pathEl = group.querySelector(`.radar-flow-line[data-flow="story"][data-edge="${key}"]`);
    return edge ? { edge, point: pathEl && radarEdgeMarkerPoint(pathEl) } : null;
  }).filter(Boolean);
  layer.innerHTML = items.map(({ point }, index) => point
    ? `<span class="radar-edge-marker" style="left:${point.x.toFixed(1)}px;top:${point.y.toFixed(1)}px">${index + 1}</span>` : "").join("");
  if (list) {
    list.innerHTML = items.map(({ edge }, index) => `<li><b>${index + 1}</b><span><strong>${escapeHtml(edge.from)} ${edge.bidirectional ? "&harr;" : "&rarr;"} ${escapeHtml(edge.to)}</strong> ${escapeHtml(edge.label || "")}</span></li>`).join("");
  }
}

// The single source of truth for "what WATCH RADAR JOURNEY currently has lit
// up", applied both right after a step change and after every diagram
// relayout (layoutRadarFlowLines calls this too — see the comment there).
function applyRadarStoryFlowState() {
  const group = document.getElementById("radar-flow-lines");
  if (!group) return;
  group.querySelectorAll(".radar-flow-line[data-edge]").forEach(path => {
    path.classList.toggle("is-active-flow", radarStoryActiveEdgeKeys.has(path.dataset.edge));
  });
  renderRadarStoryEdgeTooltips(radarStoryActiveEdgeKeys);
}

const radarVisualStageEl = document.getElementById("radar-visual-stage");
if (radarVisualStageEl && typeof ResizeObserver !== "undefined") {
  new ResizeObserver(scheduleRadarFlowLayout).observe(radarVisualStageEl);
}
window.addEventListener("resize", scheduleRadarFlowLayout);

function setRadarMapMode(mode) {
  const stage = document.getElementById("radar-visual-stage");
  if (!stage) return;
  stage.dataset.mode = mode;
  const descriptions = {
    story: "The simple path from ship power to the picture shown to the operator.",
    power: "How PAU and UPS supplies are conditioned by EDR and distributed across the radar.",
    signal: "How the antenna, control racks and console exchange radar signals, data and status.",
    protect: "How dry air and environmental monitoring keep the radar safe and available.",
  };
  const description = document.getElementById("radar-mode-description");
  if (description) description.textContent = descriptions[mode] || descriptions.story;
  document.querySelectorAll("[data-radar-mode]").forEach(button => {
    const active = button.dataset.radarMode === mode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
}

const RADAR_STORY_DEFAULT_DESCRIPTION = "The simple path from ship power to the picture shown to the operator.";

// Every "simple operating journey" wire that touches a given machine — lit up so the
// operator can see current/data actually arrive at, and leave from, that piece of
// equipment, instead of just the machine's own icon flashing in isolation.
function radarStoryEdgesFor(code) {
  return RADAR_MAP_EDGES.filter(edge => edge.flow === "story" && (edge.from === code || edge.to === code));
}

function setRadarStoryActiveEdges(code) {
  radarStoryActiveEdgeKeys = new Set(radarStoryEdgesFor(code).map(edge => `${edge.from}-${edge.to}`));
  applyRadarStoryFlowState();
}

function stopRadarMapStory() {
  radarMapStoryToken += 1; // cancels any in-flight playRadarMapStory loop
  document.getElementById("radar-map-play")?.classList.remove("is-playing");
  document.getElementById("radar-visual-stage")?.classList.remove("is-story-playing");
  const connections = document.getElementById("radar-story-connections");
  if (connections) connections.hidden = true;
  focusRadarMapNode("");
  setRadarStoryActiveEdges("");
  const description = document.getElementById("radar-mode-description");
  if (description) {
    description.textContent = RADAR_STORY_DEFAULT_DESCRIPTION;
    description.classList.remove("is-story-live");
  }
}

function radarMapDelay(ms) {
  return new Promise(resolve => window.setTimeout(resolve, ms));
}

// The journey the 01-05 lanes above describe, in the order power and signal actually
// travel: ship supply in, converging on EDR, out to the antenna, then back through
// processing to the operator's screen. Stays on the single "story" layer throughout —
// switching mode tabs mid-tour was replaced with lighting up each machine's own wires
// (via setRadarStoryActiveEdges) the moment the playhead reaches it.
const RADAR_STORY_ORDER = ["PAU", "UPS", "EMCU", "EDR", "ADPG", "AAG", "TCU", "PCR", "CPR", "EC", "DAVC"];

async function playRadarMapStory() {
  radarMapStoryToken += 1;
  const token = radarMapStoryToken;
  document.getElementById("radar-map-play")?.classList.add("is-playing");
  // Spotlight mode: everything except the current machine and its own wires dims right
  // down, so the step the playhead is on is unmistakable at a glance — not just a small
  // scale/glow change easy to miss on a busy diagram.
  document.getElementById("radar-visual-stage")?.classList.add("is-story-playing");
  const connections = document.getElementById("radar-story-connections");
  if (connections) connections.hidden = false;
  setRadarMapMode("story");
  const description = document.getElementById("radar-mode-description");
  description?.classList.add("is-story-live");
  for (const code of RADAR_STORY_ORDER) {
    if (token !== radarMapStoryToken) return;
    const node = RADAR_MAP_NODES[code];
    focusRadarMapNode(code);
    setRadarStoryActiveEdges(code);
    if (description && node) description.textContent = `NOW AT ${code}: ${node.friendly}. ${node.role}`;
    await radarMapDelay(1900);
    if (token !== radarMapStoryToken) return;
  }
  if (token === radarMapStoryToken) stopRadarMapStory();
}

subsystemPickerView?.addEventListener("click", event => {
  const target = event.target.closest?.("[data-radar-mode], #radar-map-play");
  if (!target) return;
  if (target.id === "radar-map-play") { playRadarMapStory(); return; }
  if (target.dataset.radarMode) { stopRadarMapStory(); setRadarMapMode(target.dataset.radarMode); }
});

// The chosen subsystem lives in the address (#subsystem/AAG) so the browser's
// Back and Forward buttons move between the picker and each guide.
const SUBSYSTEM_ROUTE = /^#subsystem(?:\/([A-Za-z0-9_-]+))?$/;
function setSubsystemAddress(code, mode) {
  const hash = code ? `#subsystem/${encodeURIComponent(code)}` : "#subsystem";
  if (mode === "none" || location.hash === hash) return;
  history[mode === "replace" ? "replaceState" : "pushState"]({ subsystem: code || null }, "", hash);
}
function clearSubsystemAddress() {
  if (SUBSYSTEM_ROUTE.test(location.hash)) history.replaceState(null, "", location.pathname + location.search);
}
function subsystemGuideOpen() {
  return subsystemScreen?.style.display !== "none" && subsystemTour.style.display !== "none";
}
// Opens whatever the address names; returns false when it names no subsystem page.
function openSubsystemFromAddress() {
  const match = SUBSYSTEM_ROUTE.exec(location.hash);
  if (!match || !currentUser || logoutUnconfirmed) return false;
  if (subsystemScreen.style.display === "none") showScreen("subsystem");
  if (match[1]) openSubsystemTour(decodeURIComponent(match[1]).toUpperCase(), { history: "none" });
  else openSubsystemWalkthrough({ history: "none" });
  return true;
}
window.addEventListener("popstate", () => {
  if (openSubsystemFromAddress()) return;
  if (subsystemGuideOpen()) openSubsystemWalkthrough({ history: "none" });
});

function setSubsystemHeader(eyebrow, title, subtitle, guide) {
  document.getElementById("subsystem-header-eyebrow").textContent = eyebrow;
  document.getElementById("subsystem-header-title").textContent = title;
  document.getElementById("subsystem-header-sub").textContent = subtitle;
  subsystemPickerActions.hidden = guide;
  subsystemGuideActions.hidden = !guide;
}

function openSubsystemWalkthrough({ history: historyMode = "replace" } = {}) {
  stopRadarMapStory();
  subsystemScreen?.classList.remove("subsystem-tour-open");
  setRadarMapMode("story");
  window.SubsystemModelViewer?.clear();
  subsystemTour.style.display = "none";
  subsystemPickerView.style.display = "block";
  setSubsystemAddress(null, historyMode);
  renderSubsystemPicker();
  if (!subsystemListLoaded) loadSubsystemPicker();
  else renderRadarVisualMap();
  scheduleRadarFlowLayout();
}

async function loadSubsystemPicker() {
  const layer = document.getElementById("radar-map-node-layer");
  if (layer) layer.innerHTML = `<div class="radar-map-loading">Loading approved radar equipment…</div>`;
  try {
    const res = await fetch(API_BASE + "/reference/subsystems");
    if (!res.ok) throw new Error("Equipment list unavailable");
    const data = await res.json();
    subsystemPickerItems = data.subsystems || [];
    subsystemListLoaded = true;
    renderSubsystemPicker();
    renderSubsystemSwitch(currentSubsystemData?.subsystem);
    renderRadarVisualMap();
    await loadRadarMapDetails();
  } catch (err) {
    if (layer) layer.innerHTML = `<div class="radar-map-loading">Could not load the radar equipment. ${escapeHtml(err.message)}</div>`;
    subsystemCardGrid.innerHTML = subsystemNotice("Could not load the subsystems", err.message);
  }
}

const subsystemNotice = (title, text) => `<div class="ss-none"><b>${escapeHtml(title)}</b>${escapeHtml(text)}</div>`;
const subsystemCountLabel = (count, one, many = one + "s") => `${count} ${count === 1 ? one : many}`;

// SubsystemPicker: one card per subsystem, filtered by the header search.
// Task and start-step counts appear once each subsystem's details arrive.
function renderSubsystemPicker() {
  const count = subsystemPickerItems.length;
  setSubsystemHeader("Radar system map", "Choose a subsystem",
    `Open any of the ${count ? count + " " : ""}subsystems to see its 3D model, diagrams and maintenance tasks.`, false);
  if (!subsystemListLoaded) return;
  const needle = subsystemSearchQuery.trim().toLowerCase();
  const items = subsystemPickerItems.filter(item =>
    !needle || `${item.code} ${item.full_name || ""} ${item.description || ""}`.toLowerCase().includes(needle));
  if (!items.length) {
    subsystemCardGrid.innerHTML = count ? subsystemNotice("No subsystems found", "Try a different search.") : subsystemNotice("No subsystems yet", "No approved subsystems are available.");
    return;
  }
  subsystemCardGrid.innerHTML = items.map(item => {
    const detail = radarMapDetailsLoaded ? radarMapDetails.get(item.code) : null;
    const tasks = detail ? radarMaintenanceCount(detail) : null;
    const steps = detail?.startup_procedure?.steps?.length || 0;
    // Equipment picture from "Subsystem Logo/<CODE>.png"; a missing file falls back to the code badge.
    return `<button type="button" class="ss-card" data-subsystem-open="${escapeHtml(item.code)}" aria-label="Open the ${escapeHtml(item.code)} equipment guide">
      <span class="ss-card-media"><img src="/static/subsystem-logos/${encodeURIComponent(item.code)}.png" alt="" loading="lazy" decoding="async"><span class="ss-code">${escapeHtml(item.code)}</span></span>
      <span class="ss-card-head"><b>${escapeHtml(item.full_name || item.code)}</b></span>
      <span class="ss-card-desc">${escapeHtml(item.description || "")}</span>
      <span class="ss-card-foot">${tasks === null ? "" : `<span class="ss-chip">${subsystemCountLabel(tasks, "task")}</span>`}${steps ? `<span class="ss-chip">${subsystemCountLabel(steps, "start step")}</span>` : ""}<span class="ss-card-go">Open <span aria-hidden="true">&rarr;</span></span></span>
    </button>`;
  }).join("");
}

// Image errors do not bubble, so listen in the capture phase.
subsystemCardGrid?.addEventListener("error", event => {
  if (event.target.matches?.(".ss-card-media img")) { event.target.closest(".ss-card").classList.add("ss-card--no-image"); event.target.remove(); }
}, true);

subsystemCardGrid?.addEventListener("click", event => {
  const card = event.target.closest("[data-subsystem-open]");
  if (card) openSubsystemTour(card.dataset.subsystemOpen);
});
subsystemSearch?.addEventListener("input", () => {
  subsystemSearchQuery = subsystemSearch.value;
  renderSubsystemPicker();
});

function renderSubsystemSwitch(selectedCode) {
  if (!subsystemSwitch) return;
  const items = subsystemPickerItems.length ? subsystemPickerItems : (selectedCode ? [{ code: selectedCode, full_name: currentSubsystemData?.full_name }] : []);
  subsystemSwitch.innerHTML = items.map(item => {
    const name = item.full_name || item.code;
    const short = name.length > 34 ? name.slice(0, 32) + "…" : name;
    return `<option value="${escapeHtml(item.code)}" ${item.code === selectedCode ? "selected" : ""}>${escapeHtml(item.code)} - ${escapeHtml(short)}</option>`;
  }).join("");
}
subsystemSwitch?.addEventListener("change", () => openSubsystemTour(subsystemSwitch.value));
tourModelReset?.addEventListener("click", () => window.SubsystemModelViewer?.resetView());

// The guide's tabs stick just under the sticky page header, whatever its height.
if (subsystemTop && "ResizeObserver" in window) {
  new ResizeObserver(() => subsystemScreen.style.setProperty("--ss-top-h", subsystemTop.offsetHeight + "px")).observe(subsystemTop);
}

async function loadRadarMapDetails() {
  if (radarMapDetailsLoaded || !subsystemPickerItems.length) return;
  const entries = await Promise.all(subsystemPickerItems.map(async summary => {
    try {
      const response = await fetch(API_BASE + `/reference/subsystems/${encodeURIComponent(summary.code)}`);
      const payload = response.ok ? await response.json() : null;
      return [summary.code, payload?.data || summary];
    } catch (_) {
      return [summary.code, summary];
    }
  }));
  radarMapDetails = new Map(entries);
  radarMapDetailsLoaded = true;
  renderRadarVisualMap();
  renderSubsystemPicker();
}

let subsystemTourToken = 0;
async function openSubsystemTour(code, { history: historyMode = "push" } = {}) {
  const token = ++subsystemTourToken;
  stopRadarMapStory();
  subsystemScreen?.classList.add("subsystem-tour-open");
  subsystemPickerView.style.display = "none";
  subsystemTour.style.display = "block";
  subsystemScreen?.scrollTo?.({ top: 0, behavior: "auto" });
  window.scrollTo?.({ top: 0, behavior: "auto" });
  setSubsystemAddress(code, historyMode);
  setSubsystemHeader(`Radar system map · ${code}`, `${code} equipment guide`, "Model, visuals and maintenance tasks", true);
  renderSubsystemSwitch(code);
  if (!subsystemListLoaded) loadSubsystemPicker();
  tourHeroName.textContent = "Loading...";
  tourHeroDesc.textContent = "";
  tourHeroCode.textContent = code;
  tourHeroStats.innerHTML = "";
  tourSectionImages.hidden = true;
  tourTabs.innerHTML = "";
  tourTabPanel.innerHTML = "";

  try {
    const res = await fetch(API_BASE + `/reference/subsystems/${encodeURIComponent(code)}`);
    if (!res.ok) throw new Error("Subsystem not found");
    const data = await res.json();
    if (token !== subsystemTourToken) return;
    currentSubsystemData = data.data;
    renderSubsystemTour(currentSubsystemData);
  } catch (err) {
    if (token !== subsystemTourToken) return;
    window.SubsystemModelViewer?.clear();
    tourHeroName.textContent = "Could not load subsystem";
    tourHeroDesc.textContent = err.message;
  }
}

// A unit written as a key suffix (width_mm, weight_kg, ...) reads as clutter
// once it's glued onto a label ("Dimensions With Antidrip Width Mm") — pull
// it off the key and onto the value instead ("Width" / "711.3 mm"). Mirrors
// subsystem_detail_service.py's _UNIT_SUFFIXES on the Oculus side.
const SPEC_UNIT_SUFFIXES = { mm: "mm", kg: "kg", minutes: "min", minute: "min", vdc: "VDC", vac: "VAC", hz: "Hz", kva: "kVA", kw: "kW", rpm: "RPM", mbar: "mbar", ah: "Ah" };
function titleCase(text) {
  return text.replace(/_/g, " ").trim().replace(/\b\w/g, ch => ch.toUpperCase());
}
function labelAndUnitForKey(key) {
  const lower = String(key).toLowerCase();
  for (const suffix in SPEC_UNIT_SUFFIXES) {
    if (lower.endsWith("_" + suffix)) {
      return { label: titleCase(key.slice(0, -(suffix.length + 1))), unit: SPEC_UNIT_SUFFIXES[suffix] };
    }
  }
  return { label: titleCase(key), unit: null };
}

// Flattens the (arbitrarily nested) specifications object into short {label,
// value} leaf rows. Deliberately keeps only the leaf key as the label (not the
// full "PAU-I Dimensions With Antidrip Width" parent chain) — this feeds the
// stat tiles on the identity card, where "Width" reads far better than a
// five-word path; the complete grouped breakdown lives in the Key details tab.
function flattenSpecRows(value, out = []) {
  if (value === undefined || value === null || value === "") return out;
  if (Array.isArray(value)) {
    value.forEach(item => flattenSpecRows(item, out));
    return out;
  }
  if (typeof value === "object") {
    Object.entries(value).forEach(([k, v]) => {
      if (v !== null && typeof v === "object") { flattenSpecRows(v, out); return; }
      if (v === undefined || v === null || v === "") return;
      const { label, unit } = labelAndUnitForKey(k);
      out.push({ label, value: unit ? `${v} ${unit}` : String(v) });
    });
    return out;
  }
  return out;
}

// Identity-card stat tiles. A stat shows only when the specifications hold
// exactly one value for it; equipment with several (PAU-I and PAU-II widths)
// leaves the tile out rather than guessing — Key details lists them all.
const SUBSYSTEM_STATS = ["Weight", "Length", "Width", "Height", "Type"];
function subsystemIdentityStats(specifications) {
  const flat = flattenSpecRows(specifications);
  return SUBSYSTEM_STATS.map(label => {
    const values = [...new Set(flat.filter(row => row.label.toLowerCase() === label.toLowerCase()).map(row => row.value))];
    return values.length === 1 ? { label, value: values[0] } : null;
  }).filter(Boolean);
}

// Key details: each nested specification becomes a card of label/value rows;
// top-level single values are collected into a "General" card first.
function specRowsFor(value, prefix = "", rows = []) {
  if (value === undefined || value === null || value === "") return rows;
  if (Array.isArray(value)) {
    if (value.every(item => item === null || typeof item !== "object")) {
      const text = value.filter(item => item !== null && item !== "").join(", ");
      if (text) rows.push({ label: prefix.trim() || "Values", value: text });
    } else value.forEach(item => specRowsFor(item, prefix, rows));
    return rows;
  }
  if (typeof value === "object") {
    Object.entries(value).forEach(([key, child]) => {
      const { label, unit } = labelAndUnitForKey(key);
      if (child !== null && typeof child === "object") specRowsFor(child, `${prefix}${label} `, rows);
      else if (child !== undefined && child !== null && child !== "") rows.push({ label: prefix + label, value: unit ? `${child} ${unit}` : String(child) });
    });
    return rows;
  }
  rows.push({ label: prefix.trim() || "Value", value: String(value) });
  return rows;
}
function subsystemSpecGroups(specifications = {}) {
  const general = [];
  const groups = [];
  Object.entries(specifications).forEach(([key, value]) => {
    const { label, unit } = labelAndUnitForKey(key);
    if (value !== null && typeof value === "object") {
      const rows = specRowsFor(value);
      if (rows.length) groups.push({ title: label, rows });
    } else if (value !== undefined && value !== null && value !== "") {
      general.push({ label, value: unit ? `${value} ${unit}` : String(value) });
    }
  });
  return general.length ? [{ title: "General", rows: general }, ...groups] : groups;
}

async function askAiAboutMaintenanceTask(sub, freqLabel, task) {
  showScreen("app");
  await initializeAssistantHistory();
  if (!currentUser) return;
  questionInput.value = `I need to complete the ${freqLabel.toLowerCase()} maintenance task "${task.task_name}" for the ${sub.full_name || sub.subsystem} (${sub.subsystem}). Give me the approved procedure, safety checks, required tools, and completion verification.`;
  sendQuestion();
}

const SUBSYSTEM_INTERVALS = { daily: "Daily", weekly: "Weekly", monthly: "Monthly", quarterly: "Quarterly", half_yearly: "Half-yearly", annual: "Annual" };
const SUBSYSTEM_CHECK_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7"/></svg>';

function subsystemIntervals(sub) {
  const maint = sub.maintenance_tasks || {};
  return Object.keys(SUBSYSTEM_INTERVALS).filter(freq => Array.isArray(maint[freq]) && maint[freq].length);
}

// GuideTabs: the four sections, each with the number of items it holds.
function subsystemGuideTabs(sub) {
  const maint = sub.maintenance_tasks || {};
  return [
    { key: "specs", label: "Key details", count: subsystemSpecGroups(sub.specifications || {}).length },
    { key: "startup", label: "Start equipment", count: sub.startup_procedure?.steps?.length || 0 },
    { key: "maintenance", label: "Regular maintenance", count: subsystemIntervals(sub).reduce((total, freq) => total + maint[freq].length, 0) },
    { key: "tests", label: "Checks & tests", count: Array.isArray(sub.test_procedures) ? sub.test_procedures.length : 0 },
  ];
}

function renderSubsystemTour(sub) {
  const code = sub.subsystem || "";
  tourHeroCode.textContent = code;
  tourHeroName.textContent = sub.full_name || code;
  tourHeroDesc.textContent = sub.description || "";
  setSubsystemHeader(`Radar system map · ${code}`, `${code || "Subsystem"} equipment guide`, "Model, visuals and maintenance tasks", true);
  renderSubsystemSwitch(code);
  window.dispatchEvent(new CustomEvent("navika:subsystem-model", { detail: { code } }));

  renderGuideIdentity(sub);
  renderDiagramGallery(sub);
  const tabs = subsystemGuideTabs(sub);
  subsystemGuideTab = (tabs.find(tab => tab.count) || tabs[0]).key;
  subsystemGuideInterval = subsystemIntervals(sub)[0] || null;
  renderGuideTabs(sub);
}

function renderGuideIdentity(sub) {
  tourHeroStats.innerHTML = subsystemIdentityStats(sub.specifications || {}).map(stat =>
    `<div class="ss-stat${stat.label === "Type" ? " ss-stat--wide" : ""}"><small>${escapeHtml(stat.label)}</small><b>${escapeHtml(stat.value)}</b></div>`).join("");
}

// DiagramGallery: lazy-loaded thumbnails; the shared picture viewer handles
// Previous/Next, arrow keys and Escape.
function renderDiagramGallery(sub) {
  const images = Array.isArray(sub.images) ? sub.images : [];
  tourSectionImages.hidden = !images.length;
  tourImagesCount.textContent = subsystemCountLabel(images.length, "image");
  tourFilmstrip.innerHTML = images.map((img, i) => `
    <button type="button" class="ss-thumb" data-index="${i}" aria-label="Open picture: ${escapeHtml(img.name || `Picture ${i + 1}`)}">
      <img src="${escapeHtml(img.url)}" alt="" loading="lazy" decoding="async">
      <span>${escapeHtml(img.name || "")}</span>
    </button>`).join("");
  tourFilmstrip.querySelectorAll(".ss-thumb").forEach(btn => {
    btn.addEventListener("click", () => {
      galleryCurrentImages = images;
      openLightbox(Number(btn.dataset.index), sub.full_name || sub.subsystem || "Radar system map", btn);
    });
  });
}

function renderGuideTabs(sub, focusTab = false) {
  const tabs = subsystemGuideTabs(sub);
  tourTabs.innerHTML = tabs.map(tab => {
    const selected = tab.key === subsystemGuideTab;
    return `<button type="button" role="tab" class="ss-tab${selected ? " is-active" : ""}${tab.count ? "" : " is-empty"}" id="tour-tab-${tab.key}" data-tab="${tab.key}" aria-selected="${selected}" aria-controls="tour-tab-panel" tabindex="${selected ? 0 : -1}">${escapeHtml(tab.label)}${tab.count ? `<i>${tab.count}</i>` : ""}</button>`;
  }).join("");
  tourTabPanel.setAttribute("aria-labelledby", `tour-tab-${subsystemGuideTab}`);
  renderGuidePanel(sub);
  if (focusTab) document.getElementById(`tour-tab-${subsystemGuideTab}`)?.focus();
}

tourTabs?.addEventListener("click", event => {
  const tab = event.target.closest("[data-tab]");
  if (!tab || !currentSubsystemData) return;
  subsystemGuideTab = tab.dataset.tab;
  renderGuideTabs(currentSubsystemData, true);
});
tourTabs?.addEventListener("keydown", event => {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key) || !currentSubsystemData) return;
  event.preventDefault();
  const keys = subsystemGuideTabs(currentSubsystemData).map(tab => tab.key);
  const index = keys.indexOf(event.target.closest("[data-tab]")?.dataset.tab || subsystemGuideTab);
  const next = event.key === "Home" ? 0 : event.key === "End" ? keys.length - 1
    : (index + (event.key === "ArrowRight" ? 1 : -1) + keys.length) % keys.length;
  subsystemGuideTab = keys[next];
  renderGuideTabs(currentSubsystemData, true);
});

function renderGuidePanel(sub) {
  if (subsystemGuideTab === "specs") tourTabPanel.innerHTML = renderKeyDetailsPanel(sub);
  else if (subsystemGuideTab === "startup") tourTabPanel.innerHTML = renderStartEquipmentPanel(sub);
  else if (subsystemGuideTab === "maintenance") renderMaintenancePanel(sub);
  else tourTabPanel.innerHTML = renderChecksPanel(sub);
}

function renderKeyDetailsPanel(sub) {
  const groups = subsystemSpecGroups(sub.specifications || {});
  if (!groups.length) return subsystemNotice("No key details yet", "The specifications for this subsystem have not been added.");
  return `<div class="ss-key-grid">${groups.map(group => `<div class="ss-key-card"><h3>${escapeHtml(group.title)}</h3>${group.rows.map(row =>
    `<div class="ss-key-row"><span>${escapeHtml(row.label)}</span><b>${escapeHtml(row.value)}</b></div>`).join("")}</div>`).join("")}</div>`;
}

function renderStartEquipmentPanel(sub) {
  const sp = sub.startup_procedure;
  if (!sp || !Array.isArray(sp.steps) || !sp.steps.length) return subsystemNotice("No start sequence yet", "The start-up steps for this subsystem have not been added.");
  const warnings = Array.isArray(sp.safety_warnings) ? sp.safety_warnings : [];
  return `<div class="ss-lead">
      ${sp.sequence ? `<span>Sequence <b>#${escapeHtml(String(sp.sequence))}</b></span>` : ""}
      ${sp.estimated_time_minutes ? `<span>Estimated time <b>${escapeHtml(String(sp.estimated_time_minutes))} min</b></span>` : ""}
      <span>Follow each step in order and confirm the check before moving on</span>
    </div>
    ${warnings.length ? `<div class="ss-warnings" role="note"><b>Safety warnings</b><ul>${warnings.map(w => `<li>${escapeHtml(w)}</li>`).join("")}</ul></div>` : ""}
    <ol class="ss-timeline">${sp.steps.map((step, i) => `
      <li class="ss-step"><span class="ss-step-no" aria-hidden="true">${escapeHtml(String(step.step || i + 1))}</span><div class="ss-step-body">
        <b>${escapeHtml(step.action || "")}</b>
        ${step.verification ? `<div class="ss-step-ok">${SUBSYSTEM_CHECK_ICON}<span>${escapeHtml(step.verification)}</span></div>` : ""}
        ${step.note ? `<div class="ss-step-note">${escapeHtml(step.note)}</div>` : ""}
      </div></li>`).join("")}</ol>`;
}

// Regular maintenance: interval buttons for the intervals that have tasks;
// every task card carries its own "Ask AI" action, which hands the exact task
// and subsystem to the assistant as a ready-made question.
function renderMaintenancePanel(sub) {
  const maint = sub.maintenance_tasks || {};
  const freqs = subsystemIntervals(sub);
  if (!freqs.length) { tourTabPanel.innerHTML = subsystemNotice("No scheduled maintenance", "No tasks are recorded for this subsystem."); return; }
  if (!freqs.includes(subsystemGuideInterval)) subsystemGuideInterval = freqs[0];
  const freq = subsystemGuideInterval;
  tourTabPanel.innerHTML = `<p class="ss-panel-hint">Choose a schedule interval to see what work is due</p>
    <div class="ss-intervals" role="group" aria-label="Maintenance interval">${freqs.map(f =>
      `<button type="button" class="ss-interval${f === freq ? " is-active" : ""}" data-interval="${f}" aria-pressed="${f === freq}">${SUBSYSTEM_INTERVALS[f]}<i>${maint[f].length}</i></button>`).join("")}</div>
    ${maint[freq].map((task, i) => `
      <article class="ss-task">
        <div class="ss-task-head"><h3>${escapeHtml(task.task_name || "")}</h3>${task.duration_minutes ? `<span class="ss-duration">${escapeHtml(String(task.duration_minutes))} min</span>` : ""}</div>
        ${task.description ? `<p>${escapeHtml(task.description)}</p>` : ""}
        ${Array.isArray(task.tools_required) && task.tools_required.length ? `<div class="ss-tools" aria-label="Tools required">${task.tools_required.map(tool => `<span>${escapeHtml(tool)}</span>`).join("")}</div>` : ""}
        <button type="button" class="wp-btn ss-ask" data-ask-index="${i}">Ask AI about this task</button>
      </article>`).join("")}`;
  tourTabPanel.querySelectorAll("[data-interval]").forEach(btn => btn.addEventListener("click", () => {
    subsystemGuideInterval = btn.dataset.interval;
    renderMaintenancePanel(sub);
    tourTabPanel.querySelector(`[data-interval="${subsystemGuideInterval}"]`)?.focus();
  }));
  tourTabPanel.querySelectorAll("[data-ask-index]").forEach(btn => btn.addEventListener("click", () =>
    askAiAboutMaintenanceTask(sub, freq.replace("_", "-"), maint[freq][Number(btn.dataset.askIndex)])));
}

function renderChecksPanel(sub) {
  const tests = Array.isArray(sub.test_procedures) ? sub.test_procedures : [];
  if (!tests.length) return subsystemNotice("No checks or tests", "No optional checks are recorded for this subsystem.");
  return `<p class="ss-panel-hint">Optional. Open these to verify the equipment is operating correctly.</p>
    ${tests.map(test => `<article class="ss-check">
      <h3>${escapeHtml(test.test_name || "")}</h3>
      ${test.purpose ? `<p>${escapeHtml(test.purpose)}</p>` : ""}
      ${Array.isArray(test.procedure) && test.procedure.length ? `<ol>${test.procedure.map(step => `<li>${escapeHtml(step)}</li>`).join("")}</ol>` : ""}
      ${test.acceptance ? `<div class="ss-acceptance"><b>Acceptance:</b> ${escapeHtml(test.acceptance)}</div>` : ""}
    </article>`).join("")}`;
}

subsystemTourBackBtn.addEventListener("click", () => openSubsystemWalkthrough({ history: "push" }));

const BACKEND_READY_TIMEOUT_MS = 5 * 60 * 1000; // matches Start_NAVIKA.exe's own give-up point
const BACKEND_POLL_INTERVAL_MS = 1200;

// The backend can't answer anything -- not even a clean "still starting"
// response -- until its embedding/RAG/TTS models finish loading at import
// time (see backend/rag_server.py's module-level setup), so one health
// check is either instant or flat-out unreachable, never a useful middle
// state. Poll instead of guessing a fixed splash duration, and say how
// long it has actually been waiting. This same loop runs both on first
// load and on every later page reload, so a reload while the backend is
// (re)starting shows real progress too, not just a blind fixed delay.
async function waitForBackendReady(onTick) {
  const startedAt = Date.now();
  for (;;) {
    const elapsedMs = Date.now() - startedAt;
    if (elapsedMs > BACKEND_READY_TIMEOUT_MS) return false;
    try {
      const res = await fetch(API_BASE + "/health", { cache: "no-store" });
      if (res.ok) return true;
    } catch (err) {
      // Not reachable yet -- expected while the backend is still starting.
    }
    onTick(Math.round(elapsedMs / 1000));
    await new Promise(resolve => setTimeout(resolve, BACKEND_POLL_INTERVAL_MS));
  }
}

// The elapsed time shows separately on the start-up screen (#sp-el).
function describeBackendWait(elapsedSeconds) {
  if (elapsedSeconds < 25) return "Connecting to the NAVIKA server.";
  return "Still starting. Loading the AI models can take a few minutes on first boot.";
}

// Cycles whichever <figure> children are currently inside the login
// showcase, in DOM order, forever -- works the same whether there are 4
// photos or 40, so loadLoginGalleryPhotos() below can freely add more
// without this needing to know the count ahead of time.
function initRadarShowcaseRotation(container) {
  const figures = [...container.querySelectorAll(":scope > figure")];
  if (!figures.length) return;
  let index = figures.findIndex(figure => figure.classList.contains("is-active"));
  if (index === -1) {
    index = 0;
    figures[0].classList.add("is-active");
  }
  if (figures.length < 2) return;
  setInterval(() => {
    figures[index].classList.remove("is-active");
    index = (index + 1) % figures.length;
    figures[index].classList.add("is-active");
  }, 7000);
}

// The login screen's curated photos are fixed markup, but the operator
// wants to add/remove Navy photos over time without a code change --
// GET /reference/login-gallery reports whatever navy_ship_<n>.(jpg|jpeg|
// png|webp) files currently exist in web/assets/, and this just appends
// one <figure> per file. If the fetch fails for any reason, the curated
// photos already in the HTML carry the showcase on their own.
async function loadLoginGalleryPhotos() {
  const showcase = document.getElementById("radar-showcase");
  if (!showcase) return;
  const brand = showcase.querySelector(".radar-showcase-brand");
  try {
    const res = await fetch(API_BASE + "/reference/login-gallery", { cache: "no-store" });
    const data = await res.json();
    (data.images || []).forEach(file => {
      const figure = document.createElement("figure");
      const img = document.createElement("img");
      img.src = "/static/assets/" + encodeURIComponent(file);
      img.alt = "Indian Navy vessel underway";
      const figcaption = document.createElement("figcaption");
      figcaption.innerHTML = "<b>INDIAN NAVY</b><span>FLEET IMAGERY</span>";
      figure.append(img, figcaption);
      showcase.insertBefore(figure, brand);
    });
  } catch (err) {
    // Fall back to the curated photos already in the markup.
  }
  initRadarShowcaseRotation(showcase);
}

const siteAnnouncementBanner = document.getElementById("site-announcement-banner");
const SITE_FEATURE_HOOKS = {
  feature_documents: ['[data-screen="documents"]', "#hub-documents-btn"],
  feature_spares: ['[data-screen="spares"]'],
  feature_screen_cast: ['[data-screen="screen-cast"]', "#hub-screen-cast-btn"],
  feature_visual_guide: [".visual-guide-launch"],
  feature_validation_mode: ["#validation-screen"],
};
const SITE_FEATURE_DETAILS = {
  feature_documents: {
    label: "Documents",
    message: "Documents are currently turned off by your Super Admin. Ask your administrator to enable this workspace.",
  },
  feature_spares: {
    label: "Spare parts",
    message: "Spare parts are currently turned off by your Super Admin. Ask your administrator to enable this workspace.",
  },
  feature_screen_cast: {
    label: "Screen cast",
    message: "Screen cast is currently turned off by your Super Admin. Ask your administrator to enable this workspace.",
  },
  feature_visual_guide: {
    label: "Visual Guide",
    message: "Visual Guide is currently turned off by your Super Admin. Ask your administrator to enable it.",
  },
  feature_validation_mode: {
    label: "Validation mode",
    message: "Validation mode is currently turned off by your Super Admin. Ask your administrator to enable it.",
  },
};
let siteFeatureState = {};
const featureDisabledToast = document.getElementById("feature-disabled-toast");
const featureDisabledToastTitle = document.getElementById("feature-disabled-toast-title");
const featureDisabledToastText = document.getElementById("feature-disabled-toast-text");
const featureDisabledToastClose = document.getElementById("feature-disabled-toast-close");
let featureDisabledToastTimer = null;
let featureDisabledToastHideTimer = null;

function isSiteFeatureEnabled(key) {
  return siteFeatureState[key] !== false;
}

function hideFeatureDisabledNotice() {
  if (!featureDisabledToast) return;
  featureDisabledToast.classList.remove("show");
  if (featureDisabledToastHideTimer) clearTimeout(featureDisabledToastHideTimer);
  featureDisabledToastHideTimer = setTimeout(() => { featureDisabledToast.hidden = true; }, 220);
}

function showFeatureDisabledNotice(key) {
  const details = SITE_FEATURE_DETAILS[key];
  if (!details || !featureDisabledToast) return;
  if (featureDisabledToastTimer) clearTimeout(featureDisabledToastTimer);
  if (featureDisabledToastHideTimer) clearTimeout(featureDisabledToastHideTimer);
  featureDisabledToastTitle.textContent = `${details.label} unavailable`;
  featureDisabledToastText.textContent = details.message;
  featureDisabledToast.hidden = false;
  requestAnimationFrame(() => featureDisabledToast.classList.add("show"));
  featureDisabledToastTimer = setTimeout(hideFeatureDisabledNotice, 6500);
}

function applySiteFeatures(features = {}) {
  siteFeatureState = { ...features };
  const showDisabledState = currentUser?.role === "superadmin";
  Object.entries(SITE_FEATURE_HOOKS).forEach(([key, selectors]) => {
    const enabled = isSiteFeatureEnabled(key);
    const visible = enabled || showDisabledState;
    selectors.forEach(selector => document.querySelectorAll(selector).forEach(element => {
      if (!element.dataset.featureOriginalTitle) element.dataset.featureOriginalTitle = element.title || "";
      element.dataset.siteFeature = key;
      // Super Admin sees disabled entries as an explicit OFF state. Regular
      // operators should not see unavailable navigation at all, so a paused
      // feature never looks like a broken link in their workspace.
      element.hidden = !visible;
      element.classList.toggle("feature-disabled", !enabled && showDisabledState);
      element.setAttribute("aria-disabled", String(!enabled));
      element.setAttribute("aria-hidden", String(!visible));
      if (!enabled && showDisabledState) element.title = `${SITE_FEATURE_DETAILS[key]?.label || "This feature"} is currently unavailable`;
      else element.title = element.dataset.featureOriginalTitle;
    }));
  });
  // Keep category labels in sync with their feature-gated links. This is
  // especially important for a regular operator: when every tool in a
  // category is disabled, the empty heading should disappear as well.
  document.querySelectorAll("#app-sidebar .side-nav-group[data-feature-group]").forEach(group => {
    const key = group.dataset.featureGroup;
    const hasVisibleOption = [...group.querySelectorAll("[data-site-feature]")].some(element => !element.hidden && element.getAttribute("aria-hidden") !== "true");
    group.hidden = !hasVisibleOption;
    group.setAttribute("aria-hidden", String(!hasVisibleOption));
    group.dataset.featureState = key && isSiteFeatureEnabled(key) ? "enabled" : "disabled";
  });

  // The Quest USB indicator only means anything to Visual Guide and Screen
  // Cast (both drive the same headset over the same cable) -- once a Super
  // Admin has switched both off there is nothing left for it to report, so
  // it should disappear along with them rather than sit there showing a
  // permanent "NOT CONNECTED" for a device nobody can use anyway.
  const questUsbNeeded = isSiteFeatureEnabled("feature_visual_guide") || isSiteFeatureEnabled("feature_screen_cast");
  if (sideUsbStatus) {
    sideUsbStatus.hidden = !questUsbNeeded;
    sideUsbStatus.setAttribute("aria-hidden", String(!questUsbNeeded));
  }
  if (questUsbNeeded) startUsbStatusPolling();
  else stopUsbStatusPolling();
}

// Disabled actions remain clickable so the user receives a clear explanation.
// Capture phase prevents the normal navigation handler from briefly opening a
// screen before the notice is shown.
document.addEventListener("click", event => {
  const target = event.target instanceof Element
    ? event.target.closest("[data-site-feature].feature-disabled")
    : null;
  if (!target) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  showFeatureDisabledNotice(target.dataset.siteFeature);
}, true);
featureDisabledToastClose?.addEventListener("click", hideFeatureDisabledNotice);

function applySiteBranding(branding) {
  if (!branding) return;
  const logoPath = branding.logo_path || "/static/branding/NavikaLogo.png?v=2";
  document.querySelectorAll("img[data-site-logo]").forEach(img => {
    img.src = logoPath;
    img.alt = `${branding.site_name || "NAVIKA"} logo`;
  });
  if (branding.site_name) document.title = document.title.replace(/^NAVIKA/, branding.site_name);
}

async function applySiteSettings() {
  // Superadmin-controlled branding/announcement/feature switches -- all
  // public, unauthenticated reads (see the /site-settings/* endpoints);
  // safe to no-op on any failure since these are cosmetic, not required
  // for the app to function.
  try {
    const [brandingRes, announcementRes, featuresRes] = await Promise.all([
      fetch(API_BASE + "/site-settings/branding", { cache: "no-store" }),
      fetch(API_BASE + "/site-settings/announcement", { cache: "no-store" }),
      fetch(API_BASE + "/site-settings/features", { cache: "no-store" }),
    ]);
    if (brandingRes.ok) {
      const branding = await brandingRes.json();
      applySiteBranding(branding);
    }
    if (announcementRes.ok) {
      const announcement = await announcementRes.json();
      if (announcement.enabled && announcement.text) {
        siteAnnouncementBanner.innerHTML = `<span class="site-announcement-copy"><i aria-hidden="true">!</i><b>NOTICE</b><span>${escapeHtml(announcement.text)}</span></span><button type="button" class="site-announcement-close" aria-label="Dismiss">&times;</button>`;
        siteAnnouncementBanner.hidden = false;
        siteAnnouncementBanner.querySelector(".site-announcement-close").addEventListener("click", () => {
          siteAnnouncementBanner.hidden = true;
        });
      } else {
        siteAnnouncementBanner.hidden = true;
      }
    }
    if (featuresRes.ok) {
      const features = await featuresRes.json();
      applySiteFeatures(features);
    }
  } catch (err) {
    // Cosmetic-only -- fail silently, the app works fine with defaults.
  }
}

async function boot() {
  applySiteSettings();
  const bootStartedAt = Date.now();
  const elapsedLabel = document.getElementById("sp-el");
  const formatElapsed = s => Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  const elapsedTimer = setInterval(() => {
    elapsedLabel.textContent = formatElapsed(Math.floor((Date.now() - bootStartedAt) / 1000));
  }, 1000);
  const track = document.getElementById("sp-track");
  loadingStatus.textContent = describeBackendWait(0);
  const ready = await waitForBackendReady(elapsedSeconds => {
    loadingStatus.textContent = describeBackendWait(elapsedSeconds);
  });
  if (!ready) {
    clearInterval(elapsedTimer);
    document.documentElement.classList.remove("sp-handoff");
    track.classList.add("is-failed");
    document.getElementById("sp-head").textContent = "NAVIKA could not start";
    document.getElementById("sp-lbl").textContent = "Start-up stopped";
    loadingStatus.textContent = "Could not reach the NAVIKA server. Make sure Start_NAVIKA is running, then reload this page.";
    return;
  }
  // Header status line only; nothing below needs its answer, so don't wait for it.
  checkHealth();
  // The first cosmetic fetch can race the backend cold start. Re-read after
  // readiness so feature switches and branding are applied deterministically.
  await applySiteSettings();
  loadLoginGalleryPhotos();
  clearInterval(elapsedTimer);
  track.classList.add("is-done");
  loadingStatus.textContent = "Everything is ready. Opening NAVIKA.";
  document.getElementById("sp-lbl").textContent = "Ready";
  // Reveal sign-in in one step: prepare it under the start-up screen (card held
  // back, ship video started), then fade the start-up screen away once.
  // Arriving from the launcher, its last frame was already the full blue
  // panel (html.sp-handoff, set in index.html's <head>), so no slide first.
  const handedOff = document.documentElement.classList.contains("sp-handoff");
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  if (!handedOff) {
    document.getElementById("sp-page").classList.add("is-going");
    await wait(900);
  }
  authScreen.classList.add("is-preparing");
  resetAuthScreen();
  showScreen(authScreen);
  await waitForLoginVideo(1500);
  // Never show both screens' content at once: the start-up content fades
  // first, then its blue background, and only then does the card rise.
  document.getElementById("sp-page").classList.add("is-leaving");
  await wait(220);
  loadingScreen.style.transition = "opacity .4s ease";
  loadingScreen.style.opacity = "0";
  await wait(400);
  loadingScreen.style.display = "none";
  authScreen.classList.remove("is-preparing");
  focusLoginField();
}

// Resolves once the sign-in background video is on screen, or after `limit` ms
// (reduced motion, or a video that cannot play: the navy scene shows instead).
function waitForLoginVideo(limit) {
  const scene = loginVideo?.parentElement;
  if (!scene || loginReducedMotion?.matches || scene.classList.contains("is-playing")) return Promise.resolve();
  return new Promise(resolve => {
    const done = () => { clearTimeout(timer); loginVideo.removeEventListener("playing", done); resolve(); };
    const timer = setTimeout(done, limit);
    loginVideo.addEventListener("playing", done);
  });
}

boot();
