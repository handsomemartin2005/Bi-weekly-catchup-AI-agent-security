# Graph content by matching strategy

A and B share the full graph. C and D retain Tool, ToolVersion, SchemaField and declared structural edges. A and C run the full matcher. B and D run the exact matcher and bypass aliases, semantic candidates, pattern lookup and neighborhood expansion. Legacy empty-graph treatments remain historical diagnostics.

For a higher-is-better endpoint, compute M4 as ((A-C)+(B-D))/2, M5 as ((A-B)+(C-D))/2 and interaction as A-B-C+D within each paired case. Aggregate by template family. Evaluate graph edges against reviewed triples and runtime matches against reviewed field-node pairs. Keep downstream endpoints separate. Shared-schema pilot performance alone cannot validate held-out matching.
