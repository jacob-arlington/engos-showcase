"""Explicit estimate-field choices shared by onboarding and ingestion."""

VELOCITY_EFFORT_FIELDS: dict[str, tuple[str, str]] = {
    "Microsoft.VSTS.Scheduling.StoryPoints": ("Story Points", "SP"),
    "Microsoft.VSTS.Scheduling.Effort": ("Effort", "Effort"),
    "Microsoft.VSTS.Scheduling.Size": ("Size", "Size"),
}

