"""Python triage agent for the n8n builder pain radar.

n8n keeps the schedule, retries and alerts. This package does the thinking:
a Claude tool-use loop that looks for duplicates, reads the forum thread and
checks the n8n release notes before it classifies a post.
"""
