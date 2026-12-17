# 0034 · Reversible trash in Lattice

Local decision extending ADR 0032. An extension record with both `state` set to `trashed` and a string
`trashedAt` opts into reversible trash. These fields are evaluated together so unrelated status values
remain visible. No change to manifest or persisted schemas is required.

The shared visible element query excludes these records and their direct children. Parent lookup matches
workspace, installation, storage context and parent UUID. Graph reads and link mutations continue to
require authorized endpoints. Restore removes the marker, preserving IDs and existing edges. Explicit
unpublication and deletion retain their existing destructive link semantics. This filter affects Lattice only.
