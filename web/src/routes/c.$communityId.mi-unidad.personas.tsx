import { createFileRoute } from "@tanstack/react-router";
import { UnitPeoplePage } from "../features/my-unit";

export const Route = createFileRoute("/c/$communityId/mi-unidad/personas")({
  component: UnitPeoplePage,
});
