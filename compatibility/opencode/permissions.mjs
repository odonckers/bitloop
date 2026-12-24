import { Permission } from "./src/permission"
import { Bus } from "./src/bus"
import { Agent } from "./src/agent"
import { Config } from "./src/config"
import { Location } from "./src/location"
import { Environment } from "./src/environment/index"
import { Flag } from "./src/flag"
import { Machines } from "./src/machine/machines"
import { SessionStore } from "./src/session/store"
import { PermissionSaved } from "./src/permission/saved"
import { LayerNode } from "@opencode/util/effect/layer-node"
import { Effect } from "effect"

export const permissions = (bus, agent) =>
  LayerNode.compile(Permission.node, {
    replacements: [
      Bus.node.mock(bus),
      Config.node.mock({ entries: () => Effect.succeed([]) }),
      Environment.node.mock({ local: true, id: Environment.localID, caseInsensitive: false }),
      Location.node.mock({ directory: "/project", project: { id: "global" }, workspaceID: undefined }),
      Flag.node.mock({}),
      Machines.node.mock({}),
      Agent.node.mock({
        resolve: () => Effect.succeed({ permissions: [{ action: "*", resource: "*", effect: "ask" }] }),
      }),
      SessionStore.node.mock({ get: () => Effect.succeed({ agent }) }),
      PermissionSaved.node.mock({ list: () => Effect.succeed([]) }),
    ],
  })
