import { createFileRoute } from "@tanstack/react-router";
import { GatesPage } from "../features/gatehouse";

export const Route = createFileRoute("/c/$communityId/porteria/porterias")({
  component: GatesPage,
});
