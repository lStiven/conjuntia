import { createFileRoute } from "@tanstack/react-router";
import { UnitDetailPage } from "../features/people";

export const Route = createFileRoute("/c/$communityId/unidades/$unitId")({
  component: UnitDetailPage,
});
