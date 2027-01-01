// The look-ups other agent sites may call, through this site's action bridge. Both return only
// what the public data files hold, so every site may call them. The page's two changes stay here.
import { READS } from "../read-actions.js";

export function registerActions(actions) {
  for (const read of READS) {
    actions.register({ ...read, effect: "read", availability: "bridge", callerOrigins: ["*"] });
  }
}
