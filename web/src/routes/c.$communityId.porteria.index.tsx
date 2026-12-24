import { createFileRoute } from "@tanstack/react-router";
import { DoorPage } from "../features/gatehouse";

export const Route = createFileRoute("/c/$communityId/porteria/")({ component: DoorPage });
