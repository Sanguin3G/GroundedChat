import Alpine from "alpinejs";
import htmx from "htmx.org";

import { chatShell, composerState, knowledgeAccordion, themeSwitcher } from "./components.js";
import { graphLabState } from "./graph.js";
import { restoreProcessState, restoreSidebarState, persistDisclosureState } from "./disclosures.js";
import { initializeHtmxLifecycle, initializeSettingsForms } from "./htmx-lifecycle.js";
import { initializeInteractions } from "./interactions.js";

// htmx reads its config from window; Alpine components are registered, not global.
window.htmx = htmx;
Alpine.data("themeSwitcher", themeSwitcher);
Alpine.data("chatShell", chatShell);
Alpine.data("composerState", composerState);
Alpine.data("knowledgeAccordion", knowledgeAccordion);
Alpine.data("graphLabState", graphLabState);

initializeInteractions();
initializeHtmxLifecycle();
document.addEventListener("toggle", persistDisclosureState, true);
restoreSidebarState();
restoreProcessState();
initializeSettingsForms();
Alpine.start();
