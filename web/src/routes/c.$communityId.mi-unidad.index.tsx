import { createFileRoute } from "@tanstack/react-router";
import { MyUnitPage } from "../features/my-unit";

export const Route = createFileRoute("/c/$communityId/mi-unidad/")({ component: MyUnitPage });
