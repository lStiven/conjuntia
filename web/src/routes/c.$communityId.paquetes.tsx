import { createFileRoute } from "@tanstack/react-router";
import { PackagesPage } from "../features/my-unit";

export const Route = createFileRoute("/c/$communityId/paquetes")({ component: PackagesPage });
