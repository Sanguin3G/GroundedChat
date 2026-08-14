import Alpine from "alpinejs";
import htmx from "htmx.org";

import {
  chatShell,
  composerState,
  knowledgeAccordion,
  themeSwitcher,
} from "./components.js";
import { graphLabState } from "./graph.js";
import { restoreProcessState, restoreSidebarState, persistDisclosureState } from "./disclosures.js";
import { initializeHtmxLifecycle, initializeSettingsForms } from "./htmx-lifecycle.js";
import { initializeInteractions } from "./interactions.js";

window.Alpine = Alpine;
window.htmx = htmx;
window.themeSwitcher = themeSwitcher;
window.chatShell = chatShell;
window.composerState = composerState;
window.knowledgeAccordion = knowledgeAccordion;
window.graphLabState = graphLabState;

initializeInteractions();
initializeHtmxLifecycle();
document.addEventListener("toggle", persistDisclosureState, true);
restoreSidebarState();
restoreProcessState();
initializeSettingsForms();
Alpine.start();
