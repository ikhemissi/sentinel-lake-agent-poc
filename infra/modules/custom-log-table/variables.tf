variable "table_name" {
  description = "Custom table name; must end with _CL."
  type        = string

  validation {
    condition     = endswith(var.table_name, "_CL")
    error_message = "Custom table names end with _CL."
  }
}

variable "plan" {
  description = "Analytics (Analytics tier, mirrored to the lake) or Auxiliary (lake only)."
  type        = string

  validation {
    condition     = contains(["Analytics", "Auxiliary"], var.plan)
    error_message = "plan must be Analytics or Auxiliary."
  }
}

variable "columns" {
  description = "Columns as the data collection rule declares them: name and type (datetime, string, int, long, real, boolean, dynamic), and optionally what the column holds (set on the table only). Include TimeGenerated."
  type        = list(object({ name = string, type = string, description = optional(string) }))
}

variable "description" {
  description = "What the table holds, in the workspace's table metadata, read by the tools that query it (ADR-0006). Empty: none."
  type        = string
  default     = ""
}

variable "total_retention_days" {
  type    = number
  default = 365
}

variable "workspace_id" {
  type = string
}

variable "rule_name" {
  description = "Data collection rule name: a Direct rule allows 3 to 30 letters, digits and '-' (GOTCHAS G20)."
  type        = string

  validation {
    condition     = can(regex("^[A-Za-z0-9][A-Za-z0-9-]{1,28}[A-Za-z0-9]$", var.rule_name))
    error_message = "A Direct data collection rule name has 3 to 30 letters, digits and '-', not at either end."
  }
}

variable "resource_group_id" {
  type = string
}

variable "location" {
  type = string
}

variable "tags" {
  type    = map(string)
  default = {}
}

variable "publisher_object_ids" {
  description = "Principals that send rows (Monitoring Metrics Publisher on the rule)."
  type        = list(string)
  default     = []
}
