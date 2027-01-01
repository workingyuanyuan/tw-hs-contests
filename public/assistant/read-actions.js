// The two look-ups, as the page and the bridge both register them. They read no page.
import { ContestData } from "./contest-data.js";
import { CATEGORIES, LEVELS, REGIONS } from "./contest-tools.js";

export const FILTERS = {
  keyword: { type: "string", maxLength: 60, description: "Words that must all be in the title, summary, category or organizer, in Traditional Chinese unless it is a name. Split by spaces. Leave out for a broad search." },
  category: { type: "string", enum: CATEGORIES, description: "Subject of the contest." },
  level: { type: "string", enum: LEVELS, description: "Who enters. 高中 senior high, 高職 vocational high, 五專 junior college, 大專 university." },
  region: { type: "string", enum: REGIONS, description: "The entrant's county or city. Nationwide contests stay in the result." },
  dueBy: { type: "string", format: "date", description: "Latest deadline, YYYY-MM-DD. Work it out from the date in a result of this turn." },
};

export const READS = [
  {
    name: "find_contests",
    description: "Find contests in Taiwan that a new entrant can still register for, sorted by deadline. Returns the date and time now in Taiwan, the total and up to `limit` contests with id, deadline, levels, regions, summary and page link. Call it before naming any contest, and again in each turn that needs it. When nothing matches, try fewer conditions or another keyword once.",
    inputSchema: {
      type: "object", additionalProperties: false,
      properties: { ...FILTERS, limit: { type: "integer", minimum: 1, maximum: 20, default: 10, description: "How many to return." } },
    },
    execute: async (args) => (await ContestData.load()).find(args),
  },
  {
    name: "get_contest",
    description: "Read one contest's record: state (open, closed, cancelled), every date, who may enter, team size, school nomination, what to hand in, fee and the rule on using AI, with sentences quoted from the organizer. Each thing to hand in names its stage: give a date for it only when the label of a date names that stage, and never the registration deadline for a later stage. A value of unknown or not_mentioned means the organizer's documents do not say it. Call it before answering about one contest, with an id from website_find_contests.",
    inputSchema: {
      type: "object", additionalProperties: false, required: ["id"],
      properties: { id: { type: "string", maxLength: 120, description: "Contest id from website_find_contests." } },
    },
    execute: async (args) => (await ContestData.load()).details(args),
  },
];
