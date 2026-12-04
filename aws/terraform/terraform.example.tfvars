# Copy to terraform.tfvars (git-ignored) and fill in.
alert_email = "you@example.com"

# M4. The partner event source appears after you create the Event Relay in Salesforce:
#   aws events list-event-sources --query "EventSources[].Name"
# salesforce_event_source_name = "aws.partner/salesforce.com/00D.../0YL..."

# M4. Setup → My Domain, and the External Client App's consumer key.
# The consumer SECRET does not go here: type it in the EventBridge console (docs/setup.md).
# salesforce_my_domain_url = "https://myorg-dev-ed.develop.my.salesforce.com"
# salesforce_client_id     = "3MVG9..."
