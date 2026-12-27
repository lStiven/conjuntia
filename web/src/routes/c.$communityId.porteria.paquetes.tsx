import { createFileRoute } from "@tanstack/react-router";
import { GatePackagesPage } from "../features/gatehouse";

export const Route = createFileRoute("/c/$communityId/porteria/paquetes")({
  component: GatePackagesPage,
});
