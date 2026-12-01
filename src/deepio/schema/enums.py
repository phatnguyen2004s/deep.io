from enum import StrEnum


class SourceFormat(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"


class DocType(StrEnum):
    PERIODIC_REPORT = "periodicReport"
    INCIDENT_REPORT = "incidentReport"
    PROCEDURE = "procedure"
    PLAYBOOK = "playbook"
    ALERT_STATS = "alertStats"
    THREAT_INTEL = "threatIntel"
    OTHER = "other"


class ElementType(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "listItem"
    TABLE = "table"
    CHART = "chart"
    FIGURE = "figure"


class ChartType(StrEnum):
    BAR = "bar"
    LINE = "line"
    PIE = "pie"
    STACKED_BAR = "stackedBar"
    OTHER = "other"


class ValueSource(StrEnum):

    CHART_XML = "chartXml"
    TEXT_LABEL = "textLabel"
    VECTOR = "vector"
    VLM = "vlm"


class AnswerStatus(StrEnum):
    ANSWERED = "answered"
    PARTIAL = "partial"
    REFUSED = "refused"
    CLARIFY = "clarify"
