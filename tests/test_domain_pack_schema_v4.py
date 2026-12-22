"""Unit tests for Domain Pack v4 schema, graph, link_blocks, and tools."""

import pytest

from synlynk.domain_pack_schema import (
    DomainPackV2,
    DomainPackV4,
    GraphDefinition,
    GraphEdge,
    GraphNode,
    LinkBlock,
    ToolCommand,
    ToolDeclaration,
    ValidationError,
    validate_pack_dict,
)


def _valid_v4_payload():
    return {
        "schema_version": "4.0",
        "industry": "software_technology",
        "domain": "mobile_applications",
        "display_name": "Mobile Applications Engineering",
        "version": "1.1.0",
        "description": "Graph-first mobile grounding guidebook",
        "graph": {
            "nodes": {
                "s12": {
                    "type": "source",
                    "title": "Android Offline Guide",
                    "url": "https://developer.android.com/topic/architecture/data-layer/offline-first",
                    "publisher": "Google",
                    "anchor": "3",
                    "applicable_versions": ["API 26+"],
                    "retrieved": "2026-12-18",
                    "expires": "2027-06-18",
                    "content_hash": "sha256:" + "a" * 64,
                    "status": "verified",
                },
                "stage:build": {
                    "type": "stage",
                    "claim": "Build stage",
                },
                "mobile:t-room": {
                    "type": "tool",
                    "claim": "Use Room for local offline persistence",
                    "why": "Provides compile-time SQL verification and Flow support",
                    "stage": "build",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.95,
                },
                "mobile:ap-unbounded-retry": {
                    "type": "anti_pattern",
                    "claim": "Avoid unbounded synchronous retries on UI thread",
                    "why": "Causes ANRs and battery drain",
                    "not_when": "Never on main thread",
                    "stage": "build",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.9,
                },
                "mobile:p-offline-queue": {
                    "type": "practice",
                    "claim": "Persist mutations in a local queue before network sync",
                    "why": "Prevents data loss when connectivity drops",
                    "applies_when": "App supports offline writes",
                    "not_when": "Strict real-time financial locks",
                    "tradeoff": "Requires conflict resolution on sync",
                    "stage": "build",
                    "stacks": ["android_kotlin"],
                    "confidence": 0.95,
                    "criticality": 1.0,
                    "steps": [
                        "Write mutation to Room outbox table",
                        "Enqueue WorkManager sync job",
                    ],
                    "verify": {
                        "name": "Verify offline queue",
                        "default_role": "test",
                        "required_stacks": ["android_kotlin"],
                        "verification_command": "./gradlew testDebugUnitTest",
                    },
                },
            },
            "edges": [
                {
                    "source": "mobile:p-offline-queue",
                    "target": "s12",
                    "type": "cites",
                    "weight": 1.0,
                },
                {
                    "source": "mobile:p-offline-queue",
                    "target": "stage:build",
                    "type": "applies_at",
                    "weight": 0.9,
                },
                {
                    "source": "mobile:p-offline-queue",
                    "target": "mobile:t-room",
                    "type": "implemented_by",
                    "weight": 0.85,
                },
                {
                    "source": "mobile:p-offline-queue",
                    "target": "mobile:ap-unbounded-retry",
                    "type": "mitigates",
                    "weight": 0.8,
                },
                {
                    "source": "mobile:t-room",
                    "target": "s12",
                    "type": "cites",
                    "weight": 1.0,
                },
                {
                    "source": "mobile:ap-unbounded-retry",
                    "target": "s12",
                    "type": "cites",
                    "weight": 1.0,
                },
            ],
        },
        "link_blocks": [
            {
                "stage": "build",
                "links": [
                    {
                        "source_id": "s12",
                        "node_id": "mobile:p-offline-queue",
                        "title": "Android Offline Guide",
                        "url": "https://developer.android.com/topic/architecture/data-layer/offline-first",
                        "anchor": "3",
                    }
                ],
            }
        ],
        "tools": {
            "gradle": {
                "bin": "./gradlew",
                "install": "Included via Gradle wrapper",
                "version_range": ">=8.0.0",
                "platform": ["linux", "macos", "windows"],
                "commands": [
                    {
                        "template": "./gradlew testDebugUnitTest",
                        "working_directory": ".",
                    }
                ],
                "verify_cmd": "./gradlew --version",
                "expected_exit": 0,
            }
        },
        "gold_key_ref": {
            "hash": "sha256:deadbeef",
        },
    }


def test_valid_v4_pack_round_trip():
    data = _valid_v4_payload()
    pack = validate_pack_dict(data)

    assert isinstance(pack, DomainPackV2)
    assert isinstance(pack, DomainPackV4)
    assert pack.schema_version == "4.0"
    assert isinstance(pack.graph, GraphDefinition)
    assert "mobile:p-offline-queue" in pack.graph.nodes
    node = pack.graph.nodes["mobile:p-offline-queue"]
    assert isinstance(node, GraphNode)
    assert node.type == "practice"
    assert node.confidence == 0.95
    assert node.verify is not None
    assert node.verify.verification_command == "./gradlew testDebugUnitTest"

    assert len(pack.graph.edges) == 6
    assert isinstance(pack.graph.edges[0], GraphEdge)
    assert pack.graph.edges[0].type == "cites"

    assert len(pack.link_blocks) == 1
    assert isinstance(pack.link_blocks[0], LinkBlock)
    assert pack.link_blocks[0].stage == "build"

    assert "gradle" in pack.tools
    tool = pack.tools["gradle"]
    assert isinstance(tool, ToolDeclaration)
    assert tool.bin == "./gradlew"
    assert len(tool.commands) == 1
    assert isinstance(tool.commands[0], ToolCommand)
    assert tool.expected_exit == 0

    assert pack.gold_key_ref == {"hash": "sha256:deadbeef"}
    assert validate_pack_dict(pack.to_dict()) == pack


def test_v4_pack_supports_v2_v3_stacks_and_functions():
    data = _valid_v4_payload()
    data["stacks"] = {
        "android_kotlin": {
            "name": "Android Kotlin",
            "ecosystem": "jvm",
            "manifest_patterns": ["build.gradle.kts"],
        }
    }
    data["functions"] = {
        "client_engineering": {
            "name": "Client Engineering",
            "workflows": {
                "build": {
                    "name": "Build",
                    "tasks": {
                        "compile": {
                            "name": "Compile",
                            "verification_command": "./gradlew compileDebugKotlin",
                        }
                    },
                }
            },
        }
    }
    pack = validate_pack_dict(data)
    assert "android_kotlin" in pack.stacks
    assert "client_engineering" in pack.functions
    v3_dict = pack.to_v3_dict()
    assert v3_dict["schema_version"] == "2.1"
    assert "graph" not in v3_dict
    assert "link_blocks" not in v3_dict
    assert "tools" not in v3_dict
    assert validate_pack_dict(v3_dict).schema_version == "2.1"


def test_node_without_cites_edge_is_rejected():
    data = _valid_v4_payload()
    data["graph"]["edges"] = [
        e for e in data["graph"]["edges"]
        if not (e["source"] == "mobile:p-offline-queue" and e["type"] == "cites")
    ]
    with pytest.raises(ValidationError, match="cites"):
        validate_pack_dict(data)


@pytest.mark.parametrize("bad_type", ["unknown", "rule", ""])
def test_invalid_node_type_raises(bad_type):
    data = _valid_v4_payload()
    data["graph"]["nodes"]["mobile:p-offline-queue"]["type"] = bad_type
    with pytest.raises(ValidationError, match="node type"):
        validate_pack_dict(data)


@pytest.mark.parametrize("bad_edge_type", ["relates_to", "unknown", ""])
def test_invalid_edge_type_raises(bad_edge_type):
    data = _valid_v4_payload()
    data["graph"]["edges"][0]["type"] = bad_edge_type
    with pytest.raises(ValidationError, match="edge type"):
        validate_pack_dict(data)


def test_edge_referencing_missing_node_raises():
    data = _valid_v4_payload()
    data["graph"]["edges"].append({
        "source": "mobile:p-offline-queue",
        "target": "mobile:does-not-exist",
        "type": "requires",
        "weight": 0.5,
    })
    with pytest.raises(ValidationError, match="target"):
        validate_pack_dict(data)


def test_cites_edge_must_target_source_node():
    data = _valid_v4_payload()
    data["graph"]["edges"][0]["target"] = "mobile:t-room"
    with pytest.raises(ValidationError, match="source"):
        validate_pack_dict(data)


@pytest.mark.parametrize("bad_stage", ["deploy", "unknown", ""])
def test_invalid_link_block_stage_raises(bad_stage):
    data = _valid_v4_payload()
    data["link_blocks"][0]["stage"] = bad_stage
    with pytest.raises(ValidationError, match="stage"):
        validate_pack_dict(data)


def test_tool_requires_bin_and_valid_version_range():
    data = _valid_v4_payload()
    data["tools"]["gradle"]["bin"] = ""
    with pytest.raises(ValidationError, match="bin"):
        validate_pack_dict(data)

    data = _valid_v4_payload()
    data["tools"]["gradle"]["version_range"] = "not-a-semver-range"
    with pytest.raises(ValidationError, match="version_range"):
        validate_pack_dict(data)


def test_tool_command_requires_template_and_int_expected_exit():
    data = _valid_v4_payload()
    data["tools"]["gradle"]["commands"] = [{"working_directory": "."}]
    with pytest.raises(ValidationError, match="template"):
        validate_pack_dict(data)

    data = _valid_v4_payload()
    data["tools"]["gradle"]["expected_exit"] = True
    with pytest.raises(ValidationError, match="expected_exit"):
        validate_pack_dict(data)


def test_confidence_and_weight_bounds():
    data = _valid_v4_payload()
    data["graph"]["nodes"]["mobile:p-offline-queue"]["confidence"] = 1.5
    with pytest.raises(ValidationError, match="confidence"):
        validate_pack_dict(data)

    data = _valid_v4_payload()
    data["graph"]["edges"][0]["weight"] = -0.1
    with pytest.raises(ValidationError, match="weight"):
        validate_pack_dict(data)
