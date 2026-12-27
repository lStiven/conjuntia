import { createFileRoute } from "@tanstack/react-router";
import { LogPage } from "../features/gatehouse";

export const Route = createFileRoute("/c/$communityId/porteria/minuta")({ component: LogPage });
