# Database

<!-- Written by scripts/reference.py. Change the code, then run it again. -->

One SQLite file in the data folder, in WAL mode, with foreign keys on. Alembic owns the schema. Before a migration the file is copied to `backups/`.

Two full-text tables, `memories_search` and `chunks_search`, follow their tables through triggers. Two more triggers refuse any `UPDATE` or `DELETE` on `audit_logs`.

```mermaid
erDiagram
  automations ||--o{ automation_nodes : automation_id
  automations ||--o{ automation_runs : automation_id
  documents ||--o{ document_chunks : document_id
  documents |o--o{ documents : duplicate_of
  conversations ||--o{ execution_plans : conversation_id
  execution_steps ||--o{ execution_runs : step_id
  execution_plans ||--o{ execution_steps : plan_id
  tools ||--o{ execution_steps : tool
  memories ||--o{ memory_entities : memory_id
  conversations ||--o{ messages : conversation_id
  projects ||--o{ project_services : project_id
```

## audit_logs

| Column | Type | |
| :-- | :-- | :-- |
| `seq` | integer | primary key |
| `at` | varchar(32) |  |
| `kind` | varchar(40) |  |
| `plan_id` | varchar(32) | may be empty |
| `step` | varchar(16) | may be empty |
| `body` | text |  |
| `previous` | varchar(64) |  |
| `digest` | varchar(64) |  |

- index on `at`
- index on `kind`
- index on `plan_id`
- unique `digest`

## automation_nodes

| Column | Type | |
| :-- | :-- | :-- |
| `id` | integer | primary key |
| `automation_id` | varchar(32) | → `automations.id`, on delete cascade |
| `position` | integer |  |
| `key` | varchar(24) |  |
| `kind` | varchar(12) |  |
| `label` | varchar(160) |  |
| `config` | json |  |
| `after` | json |  |
| `x` | float |  |
| `y` | float |  |

- index on `automation_id`
- unique `automation_id`, `key`
- check `kind IN ('trigger', 'command', 'condition', 'briefing', 'notify')`

## automation_runs

| Column | Type | |
| :-- | :-- | :-- |
| `id` | varchar(32) | primary key |
| `automation_id` | varchar(32) | → `automations.id`, on delete cascade |
| `cause` | varchar(160) |  |
| `state` | varchar(12) |  |
| `nodes` | json |  |
| `error` | text | may be empty |
| `started_at` | varchar(32) |  |
| `finished_at` | varchar(32) | may be empty |

- index on `automation_id`
- index on `started_at`
- index on `state`

## automations

| Column | Type | |
| :-- | :-- | :-- |
| `id` | varchar(32) | primary key |
| `name` | varchar(120) |  |
| `summary` | text |  |
| `enabled` | boolean |  |
| `approved` | json |  |
| `created_at` | varchar(32) |  |
| `updated_at` | varchar(32) |  |

- index on `enabled`

## conversations

| Column | Type | |
| :-- | :-- | :-- |
| `id` | varchar(32) | primary key |
| `title` | varchar(160) |  |
| `created_at` | varchar(32) |  |
| `updated_at` | varchar(32) |  |

- index on `updated_at`

## document_chunks

| Column | Type | |
| :-- | :-- | :-- |
| `id` | integer | primary key |
| `document_id` | integer | → `documents.id`, on delete cascade |
| `position` | integer |  |
| `page` | integer | may be empty |
| `first_line` | integer |  |
| `last_line` | integer |  |
| `heading` | text |  |
| `body` | text |  |
| `embedding` | blob | may be empty |

- index on `document_id`

## documents

| Column | Type | |
| :-- | :-- | :-- |
| `id` | integer | primary key |
| `root` | text |  |
| `path` | text |  |
| `title` | text |  |
| `kind` | varchar(12) |  |
| `size` | integer |  |
| `modified` | float |  |
| `digest` | varchar(64) |  |
| `duplicate_of` | integer | → `documents.id`, on delete set null, may be empty |
| `indexed_at` | varchar(32) |  |

- index on `digest`
- index on `root`
- unique `path`

## execution_plans

| Column | Type | |
| :-- | :-- | :-- |
| `id` | varchar(32) | primary key |
| `conversation_id` | varchar(32) | → `conversations.id`, on delete cascade |
| `request` | text |  |
| `language` | varchar(4) |  |
| `channel` | varchar(12) |  |
| `read_by` | varchar(12) |  |
| `automation_id` | varchar(32) | may be empty |
| `state` | varchar(12) |  |
| `reply` | text |  |
| `unclear` | json |  |
| `created_at` | varchar(32) |  |
| `finished_at` | varchar(32) | may be empty |

- index on `automation_id`
- index on `conversation_id`
- index on `created_at`
- index on `state`

## execution_runs

| Column | Type | |
| :-- | :-- | :-- |
| `id` | integer | primary key |
| `step_id` | integer | → `execution_steps.id`, on delete cascade |
| `attempt` | integer |  |
| `state` | varchar(12) |  |
| `summary` | text |  |
| `error` | text | may be empty |
| `hint` | text | may be empty |
| `evidence` | json |  |
| `data` | json |  |
| `undoable` | boolean |  |
| `started_at` | varchar(32) |  |
| `finished_at` | varchar(32) | may be empty |

- index on `step_id`
- unique `step_id`, `attempt`

## execution_steps

| Column | Type | |
| :-- | :-- | :-- |
| `id` | integer | primary key |
| `plan_id` | varchar(32) | → `execution_plans.id`, on delete cascade |
| `position` | integer |  |
| `key` | varchar(16) |  |
| `tool` | varchar(60) | → `tools.name`, on delete restrict |
| `params` | json |  |
| `title` | text |  |
| `needs` | json |  |
| `risk` | varchar(12) |  |
| `scope` | text |  |
| `scope_label` | text |  |
| `fingerprint` | varchar(64) |  |
| `decision` | varchar(8) |  |
| `reason` | text |  |
| `rememberable` | boolean |  |
| `state` | varchar(12) |  |

- index on `plan_id`
- index on `tool`
- unique `plan_id`, `key`

## memories

| Column | Type | |
| :-- | :-- | :-- |
| `id` | varchar(32) | primary key |
| `type` | varchar(12) |  |
| `content` | text |  |
| `subject` | varchar(160) | may be empty |
| `value` | text | may be empty |
| `source` | varchar(80) |  |
| `importance` | float |  |
| `pinned` | boolean |  |
| `embedding` | blob | may be empty |
| `created_at` | varchar(32) |  |
| `accessed_at` | varchar(32) |  |
| `accesses` | integer |  |

- index on `accessed_at`
- index on `subject`
- index on `type`
- check `importance BETWEEN 0 AND 1`
- check `type IN ('preference', 'fact', 'alias', 'project', 'episode', 'task')`

## memory_entities

| Column | Type | |
| :-- | :-- | :-- |
| `memory_id` | varchar(32) | primary key, → `memories.id`, on delete cascade |
| `entity` | varchar(120) | primary key |

- index on `entity`

## messages

| Column | Type | |
| :-- | :-- | :-- |
| `id` | varchar(32) | primary key |
| `conversation_id` | varchar(32) | → `conversations.id`, on delete cascade |
| `role` | varchar(8) |  |
| `text` | text |  |
| `language` | varchar(4) |  |
| `channel` | varchar(12) |  |
| `data` | json |  |
| `created_at` | varchar(32) |  |

- index on `conversation_id`, `created_at`
- check `role IN ('user', 'nexus')`

## notifications

| Column | Type | |
| :-- | :-- | :-- |
| `id` | varchar(32) | primary key |
| `kind` | varchar(20) |  |
| `title` | varchar(200) |  |
| `body` | text |  |
| `data` | json |  |
| `created_at` | varchar(32) |  |
| `due_at` | varchar(32) | may be empty |
| `read_at` | varchar(32) | may be empty |

- index on `created_at`
- index on `due_at`

## permissions

| Column | Type | |
| :-- | :-- | :-- |
| `id` | varchar(32) | primary key |
| `tool` | varchar(60) |  |
| `scope` | text |  |
| `label` | text |  |
| `created_at` | varchar(32) |  |
| `expires_at` | varchar(32) | may be empty |
| `used_at` | varchar(32) | may be empty |
| `uses` | integer |  |

- index on `expires_at`
- unique `tool`, `scope`

## phones

| Column | Type | |
| :-- | :-- | :-- |
| `id` | varchar(32) | primary key |
| `name` | varchar(60) |  |
| `key` | varchar(120) |  |
| `permissions` | json |  |
| `paired_at` | varchar(32) |  |
| `seen_at` | varchar(32) | may be empty |
| `address` | varchar(45) | may be empty |
| `counter` | bigint |  |

- unique `key`

## project_services

| Column | Type | |
| :-- | :-- | :-- |
| `id` | integer | primary key |
| `project_id` | varchar(80) | → `projects.id`, on delete cascade |
| `position` | integer |  |
| `kind` | varchar(8) |  |
| `name` | varchar(40) |  |
| `title` | varchar(160) |  |
| `argv` | json |  |
| `folder` | text |  |
| `port` | integer | may be empty |
| `compose_service` | varchar(80) | may be empty |
| `source` | text |  |
| `edited` | boolean |  |

- index on `project_id`
- unique `project_id`, `kind`, `name`
- check `kind IN ('task', 'need')`
- check `port IS NULL OR port BETWEEN 1 AND 65535`

## projects

| Column | Type | |
| :-- | :-- | :-- |
| `id` | varchar(80) | primary key |
| `name` | varchar(120) |  |
| `path` | text |  |
| `summary` | text |  |
| `stack` | json |  |
| `compose` | text | may be empty |
| `registered_at` | varchar(32) |  |
| `used_at` | varchar(32) | may be empty |

- index on `used_at`
- unique `path`

## settings

| Column | Type | |
| :-- | :-- | :-- |
| `key` | varchar(60) | primary key |
| `value` | json |  |

## system_metrics

| Column | Type | |
| :-- | :-- | :-- |
| `at` | varchar(32) | primary key |
| `cpu` | double |  |
| `memory` | double |  |
| `disk` | double |  |
| `sent` | double |  |
| `received` | double |  |
| `battery` | double | may be empty |

## tools

| Column | Type | |
| :-- | :-- | :-- |
| `name` | varchar(60) | primary key |
| `risk` | varchar(12) |  |
| `summary` | text |  |
| `enabled` | boolean |  |
