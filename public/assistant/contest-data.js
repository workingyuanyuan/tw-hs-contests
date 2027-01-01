// Loads the catalogue once for the page, the assistant and the bridge. It reads nothing from the page.
import { ContestTools } from "./contest-tools.js";

export class ContestData {
  static tools = null;

  /** The look-ups over the site's own data files, which are fetched once. */
  static load() {
    ContestData.tools ??= ContestData.read().catch((error) => {
      ContestData.tools = null;
      throw error;
    });
    return ContestData.tools;
  }

  static async read() {
    const json = async (path) => {
      const response = await fetch(new URL(path, import.meta.url));
      if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
      return response.json();
    };
    const [index, data] = await Promise.all([json("../index.json"), json("../data/contests.json")]);
    return new ContestTools(index, data);
  }
}
