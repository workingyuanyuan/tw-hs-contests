// Registers the page's look-ups and its two visible changes as website_* tools.
// agent-manifest.json loads this module through "actions.module".
import { App } from "./app.js";
import { READS, FILTERS } from "./read-actions.js";

class SiteActions {
  static registerActions(actions) {
    for (const read of READS) actions.register({ ...read, effect: "read" });
    actions.register({
      name: "show_contests",
      description: "Put matching open contests in the list on this page and the same conditions in its search form. Call it only when the visitor asks to see them on the page or to change the list. It answers no question: use website_find_contests for that. Returns how many matched and the ids shown.",
      effect: "write",
      inputSchema: { type: "object", additionalProperties: false, properties: FILTERS },
      execute: (args) => App.page.show(args),
    });
    actions.register({
      name: "show_student_notice",
      description: "Write a short notice about one open contest from its record and show it on this page with a copy button, for a teacher to pass on to students. Call it only when the visitor asks for a notice or a message to forward. It sends nothing. Returns the text, or ok false when the contest has closed.",
      effect: "write",
      inputSchema: {
        type: "object", additionalProperties: false, required: ["id"],
        properties: { id: { type: "string", maxLength: 120, description: "Contest id from website_find_contests." } },
      },
      execute: (args) => App.page.showNotice(args),
    });
  }
}

export const registerActions = SiteActions.registerActions;
