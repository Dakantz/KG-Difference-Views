/* eslint-disable */
/* tslint:disable */
// @ts-nocheck
/*
 * ---------------------------------------------------------------
 * ## THIS FILE WAS GENERATED VIA SWAGGER-TYPESCRIPT-API        ##
 * ##                                                           ##
 * ## AUTHOR: acacode                                           ##
 * ## SOURCE: https://github.com/acacode/swagger-typescript-api ##
 * ---------------------------------------------------------------
 */

/** VectorSortModality */
export enum VectorSortModality {
  Image = "image",
  Text = "text",
}

/** VectorSortDistance */
export enum VectorSortDistance {
  Cosine = "cosine",
  Euclidean = "euclidean",
  Manhattan = "manhattan",
}

/** VectorSortDirection */
export enum VectorSortDirection {
  Ascending = "ascending",
  Descending = "descending",
}

/** ResultAttributionType */
export enum ResultAttributionType {
  Topic = "topic",
  Query = "query",
}

/** RETURN_TYPE */
export enum RETURN_TYPE {
  Subject = "subject",
  Link = "link",
  Both = "both",
}

/** RELATION_TYPE */
export enum RELATION_TYPE {
  Property = "property",
  Instance = "instance",
}

/** OperationType */
export enum OperationType {
  Add = "add",
  Remove = "remove",
}

/** ModificationKind */
export enum ModificationKind {
  Start = "start",
  Link = "link",
  Constraint = "constraint",
}

/** ManifoldAlg */
export enum ManifoldAlg {
  TSNE = "TSNE",
  MDS = "MDS",
  Smacof = "smacof",
}

/** LinkSemanticType */
export enum LinkSemanticType {
  Structural = "structural",
  Similarity = "similarity",
}

/**
 * LinkQuantifierType
 * SPARQL property path modifiers, values of the editor's LinkQuantifierType.
 */
export enum LinkQuantifierType {
  Value = "+",
  Value1 = "*",
  Value2 = "?",
  BETWEEN = "BETWEEN",
  EXACTLY = "EXACTLY",
}

/** FUZZY_QUERY_ORDER */
export enum FUZZY_QUERY_ORDER {
  Score = "score",
  Instances = "instances",
}

/** ConstraintKind */
export enum ConstraintKind {
  Percentile = "percentile",
  Category = "category",
}

/** ConditionKind */
export enum ConditionKind {
  Threshold = "threshold",
  Category = "category",
  Link = "link",
}

/** ClusterMethod */
export enum ClusterMethod {
  Kmeans = "kmeans",
  Agglomerative = "agglomerative",
  Dbscan = "dbscan",
  Hdbscan = "hdbscan",
  Gmm = "gmm",
  Spectral = "spectral",
}

/** AssistantStringConstraintType */
export enum AssistantStringConstraintType {
  Equals = "equals",
  Value = "!=",
  Contains = "contains",
  Startswith = "startswith",
  Endswith = "endswith",
  Regex = "regex",
}

/** AssistantNumberConstraintType */
export enum AssistantNumberConstraintType {
  Equals = "equals",
  Less = "less",
  Greater = "greater",
}

/**
 * AggregateFunction
 * Aggregate of a subject's/subquery's variable in an aggregate query (the editor's
 * AggregateFunction, frontend/src/utils/sparql/representation/subqueries.ts); the
 * tensor_* ones are QLever's elementwise tensor aggregates (dta:sum/avg/var/std).
 */
export enum AggregateFunction {
  Count = "count",
  CountDistinct = "count_distinct",
  Sum = "sum",
  Avg = "avg",
  Min = "min",
  Max = "max",
  Sample = "sample",
  GroupConcat = "group_concat",
  TensorSum = "tensor_sum",
  TensorAvg = "tensor_avg",
  TensorVar = "tensor_var",
  TensorStd = "tensor_std",
}

/** AssistantLink */
export interface AssistantLink {
  /** Uri */
  uri: string;
  /** Label */
  label: string;
  /** Id */
  id?: string | null;
  /** From Subject Id */
  from_subject_id?: string | null;
  /** To Subject Id */
  to_subject_id?: string | null;
  /** From Subject Label */
  from_subject_label?: string | null;
  /** From Subject Uri */
  from_subject_uri?: string | null;
  /** To Subject Label */
  to_subject_label?: string | null;
  /** To Subject Uri */
  to_subject_uri?: string | null;
  /** Property Type */
  property_type?: string | null;
  /** Allow Arbitrary */
  allow_arbitrary?: boolean | null;
  quantifier?: LinkQuantifier | null;
  semantic_link_type?: LinkSemanticType | null;
}

/** AssistantSubject */
export interface AssistantSubject {
  /** Uri */
  uri: string;
  /** Label */
  label: string;
  /** Id */
  id?: string | null;
  /**
   * Subqueries
   * @default []
   */
  subqueries?: (
    | ({
        type: "boolean";
      } & BooleanSubQuery)
    | ({
        type: "date";
      } & DateSubQuery)
    | ({
        type: "image_prop";
      } & ImagePropSubQuery)
    | ({
        type: "instance_prop";
      } & InstancePropSubQuery)
    | ({
        type: "number";
      } & NumberSubQuery)
    | ({
        type: "query_prop";
      } & QueryPropSubQuery)
    | ({
        type: "string";
      } & StringSubQuery)
    | ({
        type: "subject";
      } & SubjectSubQuery)
    | ({
        type: "vector_sort";
      } & VectorSortSubQuery)
  )[];
  /** Group By */
  group_by?: boolean | null;
  aggregate?: AggregateFunction | null;
}

/** AttributeFeature */
export interface AttributeFeature {
  /** Id */
  id: string;
  /** Label */
  label: string;
  /** Used */
  used: boolean;
  /**
   * Ordered
   * @default false
   */
  ordered?: boolean;
  /**
   * Categories
   * @default []
   */
  categories?: string[];
  /**
   * Truncated
   * @default false
   */
  truncated?: boolean;
}

/** AttributePoint */
export interface AttributePoint {
  /** Query Index */
  query_index: number;
  /** Instance */
  instance: string;
  /** Dim Reduced */
  dim_reduced: number[];
  /** Values */
  values: Record<string, string | number | null>;
}

/** AttributeReduceGraph */
export interface AttributeReduceGraph {
  graph: QueryGraph;
  /** Subject Id */
  subject_id?: string | null;
}

/** AttributeReduceRequest */
export interface AttributeReduceRequest {
  graph: QueryGraph;
  /** Subject Id */
  subject_id?: string | null;
  /** Features */
  features: string[];
  /**
   * Algorithm
   * @default "umap"
   */
  algorithm?: string;
  /**
   * Compare
   * @default []
   */
  compare?: AttributeReduceGraph[];
}

/** AttributeReduction */
export interface AttributeReduction {
  /** Points */
  points: AttributePoint[];
  /** Features */
  features: AttributeFeature[];
}

/** Body_dim_reduce_search_dim_reduce_post */
export interface BodyDimReduceSearchDimReducePost {
  /** Query */
  query: string;
  /** Target Properties */
  target_properties: string[];
  /**
   * Algorithm
   * @default "umap"
   */
  algorithm?: string;
  /**
   * Remove Vectors
   * @default true
   */
  remove_vectors?: boolean;
  /**
   * Compare
   * @default []
   */
  compare?: DimReduceQuery[];
}

/** Body_load_ontology_management_ontology_post */
export interface BodyLoadOntologyManagementOntologyPost {
  /** Ontology */
  ontology: File | Blob;
}

/** BooleanSubQuery */
export interface BooleanSubQuery {
  /**
   * Type
   * @default "boolean"
   */
  type?: "boolean";
  /** Id */
  id?: string | null;
  /** Property Id */
  property_id?: string | null;
  /** Property Label */
  property_label?: string | null;
  /** Property Type */
  property_type?: string | null;
  /** Group By */
  group_by?: boolean | null;
  aggregate?: AggregateFunction | null;
  /**
   * Value
   * @default false
   */
  value?: boolean;
}

/** CandidateEntity */
export interface CandidateEntity {
  /** Identifier */
  identifier: string;
  /** Type */
  type: string;
  /**
   * Constraints
   * @default []
   */
  constraints?: Constraint[];
  /** Score */
  score: number;
  subject?: Subject | null;
}

/** CandidateRelation */
export interface CandidateRelation {
  /** Entity */
  entity: string;
  /** Relation */
  relation: string;
  /** Target */
  target: string;
  /** Score */
  score: number;
  link?: SubjectLink | null;
}

/** Candidates */
export interface Candidates {
  /**
   * Relations
   * @default []
   */
  relations?: CandidateRelation[];
  /**
   * Entities
   * @default []
   */
  entities?: CandidateEntity[];
  /**
   * Message
   * @default "Found Relations and Entities"
   */
  message?: string;
}

/** ClosestRequest */
export interface ClosestRequest {
  /** Embedding */
  embedding: number[] | null;
  /** Query */
  query: string | null;
  /** All Embeddings */
  all_embeddings: number[][];
  /**
   * N Closest
   * @default 5
   */
  n_closest?: number;
}

/** ClosestResponse */
export interface ClosestResponse {
  /** Index */
  index: number;
  /** Distance */
  distance: number;
}

/**
 * ClusterCondition
 * One condition of a rule (a constraint of the query).
 */
export interface ClusterCondition {
  /** Id */
  id: string;
  /** Attribute Key */
  attribute_key: string;
  /** Attribute Label */
  attribute_label: string;
  kind: ConditionKind;
  /** Operator */
  operator: string;
  /** Value */
  value?: string | null;
  /** Label */
  label: string;
}

/** ClusterInfo */
export interface ClusterInfo {
  /** Cluster */
  cluster: number;
  /** Label */
  label: string;
  /** Size */
  size: number;
}

/** ClusterRule */
export interface ClusterRule {
  /** Id */
  id: string;
  /** Cluster */
  cluster: number;
  /** Conditions */
  conditions: ClusterCondition[];
  /** Label */
  label: string;
  /**
   * Operations
   * @default []
   */
  operations?: Operation[];
  details?: GraphDetails | null;
  /** Precision */
  precision: number;
  /** Recall */
  recall: number;
  /** F1 */
  f1: number;
  /** Support */
  support: number;
  /** Hits */
  hits: number;
  /**
   * Matched
   * @default []
   */
  matched?: number[];
}

/** ClusterSearchRequest */
export interface ClusterSearchRequest {
  graph: QueryGraph;
  /** Subject Id */
  subject_id?: string | null;
  /** Assignments */
  assignments: Record<string, number>;
  /**
   * Cluster Labels
   * @default {}
   */
  cluster_labels?: Record<string, string>;
  /**
   * Max Conditions
   * @min 1
   * @max 3
   * @default 2
   */
  max_conditions?: number;
  /**
   * Links
   * @default true
   */
  links?: boolean;
  /**
   * Rules Per Cluster
   * @min 1
   * @max 100
   * @default 10
   */
  rules_per_cluster?: number;
  /**
   * Min F1
   * @min 0
   * @max 1
   * @default 0.2
   */
  min_f1?: number;
}

/** ClusterSearchResult */
export interface ClusterSearchResult {
  /**
   * Attribute Count
   * @default 0
   */
  attribute_count?: number;
  /**
   * Failed
   * @default []
   */
  failed?: string[];
  /**
   * Truncated
   * @default []
   */
  truncated?: string[];
  /**
   * Found
   * @default 0
   */
  found?: number;
  /** Query Count */
  query_count?: number | null;
  /**
   * Universe
   * @default []
   */
  universe?: string[];
  /**
   * Clusters
   * @default []
   */
  clusters?: ClusterInfo[];
  /**
   * Rules
   * @default []
   */
  rules?: ClusterRule[];
}

/** ClusterSuggestRequest */
export interface ClusterSuggestRequest {
  /** Points */
  points: number[][];
  /** @default "kmeans" */
  method?: ClusterMethod;
  /** N Clusters */
  n_clusters?: number | null;
  /** Eps */
  eps?: number | null;
  /** Min Samples */
  min_samples?: number | null;
  /**
   * Linkage
   * @default "ward"
   */
  linkage?: string;
  /**
   * Seed
   * @default 0
   */
  seed?: number;
}

/** ClusterSuggestion */
export interface ClusterSuggestion {
  /** Labels */
  labels: number[];
  /** N Clusters */
  n_clusters: number;
  method: ClusterMethod;
  /**
   * Params
   * @default {}
   */
  params?: Record<string, number | string | null>;
}

/** ConfigCollection */
export interface ConfigCollection {
  /** Id */
  id: string;
  /** Name */
  name: string;
  /** Description */
  description: string;
  multimodal: MultimodalConfig;
  /** The progressive discovery limits the frontend panel needs (eval_config.ProgressiveConfig). */
  progressive: ProgressiveSettings;
}

/** Constraint */
export interface Constraint {
  /** Property */
  property: string;
  /** Value */
  value: string | null;
  /** Modifier */
  modifier: string | null;
}

/** DataTensorResp */
export interface DataTensorResp {
  /** Data */
  data: number[];
  /** Type */
  type: "float32" | "float64" | "int32" | "int64";
  /** Shape */
  shape: number[];
}

/** DateSubQuery */
export interface DateSubQuery {
  /**
   * Type
   * @default "date"
   */
  type?: "date";
  /** Id */
  id?: string | null;
  /** Property Id */
  property_id?: string | null;
  /** Property Label */
  property_label?: string | null;
  /** Property Type */
  property_type?: string | null;
  /** Group By */
  group_by?: boolean | null;
  aggregate?: AggregateFunction | null;
  /** Value */
  value: string;
  /** @default "greater" */
  operator?: AssistantNumberConstraintType;
}

/** DimReduceQuery */
export interface DimReduceQuery {
  /** Query */
  query: string;
  /** Target Properties */
  target_properties: string[];
}

/** EnrichedEntitiesRelations */
export interface EnrichedEntitiesRelations {
  /**
   * Relations
   * @default []
   */
  relations?: EnrichedRelation[];
  /**
   * Entities
   * @default []
   */
  entities?: EnrichedEntity[];
  /**
   * Message
   * @default "Found Relations and Entities"
   */
  message?: string;
}

/** EnrichedEntity */
export interface EnrichedEntity {
  /** Identifier */
  identifier: string;
  /** Type */
  type: string;
  /**
   * Constraints
   * @default []
   */
  constraints?: Constraint[];
  subject: Subject;
}

/** EnrichedRelation */
export interface EnrichedRelation {
  /** Entity */
  entity: string;
  /** Relation */
  relation: string;
  /** Target */
  target: string;
  link: SubjectLink | null;
}

/** EntitiesRelations */
export interface EntitiesRelations {
  /**
   * Relations
   * @default []
   */
  relations?: Relation[];
  /**
   * Entities
   * @default []
   */
  entities?: Entity[];
  /**
   * Message
   * @default "Found Relations and Entities"
   */
  message?: string;
}

/** Entity */
export interface Entity {
  /** Identifier */
  identifier: string;
  /** Type */
  type: string;
  /**
   * Constraints
   * @default []
   */
  constraints?: Constraint[];
}

/** FuzzyQuery */
export interface FuzzyQuery {
  /** Q */
  q?: string | null;
  /** Topic Ids */
  topic_ids?: number[] | null;
  /**
   * Mix Topic Factor
   * @default 0.5
   */
  mix_topic_factor?: number | null;
  /** From Id */
  from_id?: string | string[] | null;
  /** To Id */
  to_id?: string | null;
  /**
   * Limit
   * @default 25
   */
  limit?: number | null;
  /**
   * Skip
   * @default 0
   */
  skip?: number | null;
  /** @default "both" */
  type?: RETURN_TYPE;
  /** @default "instance" */
  relation_type?: RELATION_TYPE | null;
  /** @default "score" */
  order?: FUZZY_QUERY_ORDER;
  /**
   * Include Thing
   * @default true
   */
  include_thing?: boolean;
  /**
   * Entity Type
   * @default "class"
   */
  entity_type?: string | null;
}

/** FuzzyQueryResult */
export interface FuzzyQueryResult {
  link?: SubjectLink | null;
  subject?: Subject | null;
  /**
   * Score
   * @default 0
   */
  score?: number;
  /**
   * Attributions
   * @default []
   */
  attributions?: ResultAttribution[];
}

/** FuzzyQueryResults */
export interface FuzzyQueryResults {
  /** Results */
  results: FuzzyQueryResult[];
}

/** GeneralizationQuery */
export interface GeneralizationQuery {
  /**
   * Cls
   * @default ""
   */
  cls?: string;
  /**
   * Out Link Ids
   * @default []
   */
  out_link_ids?: string[];
  /**
   * In Link Ids
   * @default []
   */
  in_link_ids?: string[];
}

/**
 * GraphDetails
 * Ontology data (keyed by graph id) the editor needs to render new elements.
 */
export interface GraphDetails {
  /**
   * Subjects
   * @default {}
   */
  subjects?: Record<string, Subject>;
  /**
   * Links
   * @default {}
   */
  links?: Record<string, SubjectLink>;
}

/** HTTPValidationError */
export interface HTTPValidationError {
  /** Detail */
  detail?: ValidationError[];
}

/** HistoryEntryIn */
export interface HistoryEntryIn {
  /** Timestamp */
  timestamp: number;
  /** Entry */
  entry: any;
}

/** HistoryInfo */
export interface HistoryInfo {
  /** Entries */
  entries: number;
  /** Version */
  version: number;
  /** Updated At */
  updated_at?: number | null;
}

/** HistoryRecord */
export interface HistoryRecord {
  /** Timestamp */
  timestamp: number;
  /** Entry */
  entry: any;
  /** Created At */
  created_at: number;
  /** Updated At */
  updated_at: number;
}

/** HistoryUpdate */
export interface HistoryUpdate {
  /**
   * Clear
   * @default false
   */
  clear?: boolean;
  /** Remove */
  remove?: number[];
  /** Upsert */
  upsert?: HistoryEntryIn[];
}

/**
 * ImagePropSubQuery
 * Query prop whose values are images (property_type in the config's image_types).
 *
 * The editor has no own class for it (a QueryProp with an image range), so it
 * always sends query_prop; this is accepted and turned into a QueryProp.
 */
export interface ImagePropSubQuery {
  /**
   * Type
   * @default "image_prop"
   */
  type?: "image_prop";
  /** Id */
  id?: string | null;
  /** Property Id */
  property_id: string;
  /** Property Label */
  property_label?: string | null;
  /** Property Type */
  property_type?: string | null;
  /** Group By */
  group_by?: boolean | null;
  aggregate?: AggregateFunction | null;
  /** Optional */
  optional?: boolean | null;
}

/** Instance */
export interface Instance {
  /**
   * Id
   * @default ""
   */
  id?: string;
  /**
   * Label
   * @default ""
   */
  label?: string;
}

/**
 * InstancePropSubQuery
 * Query prop of a result instance (InstanceQueryProp), with its value.
 */
export interface InstancePropSubQuery {
  /**
   * Type
   * @default "instance_prop"
   */
  type?: "instance_prop";
  /** Id */
  id?: string | null;
  /** Property Id */
  property_id: string;
  /** Property Label */
  property_label?: string | null;
  /** Property Type */
  property_type?: string | null;
  /** Group By */
  group_by?: boolean | null;
  aggregate?: AggregateFunction | null;
  /** Optional */
  optional?: boolean | null;
  /** Value */
  value?: string | null;
}

/** LinkQuantifier */
export interface LinkQuantifier {
  /**
   * SPARQL property path modifiers, values of the editor's LinkQuantifierType.
   * @default "+"
   */
  type?: LinkQuantifierType;
  /** Min */
  min?: number | null;
  /** Max */
  max?: number | null;
}

/** ManifoldRequest */
export interface ManifoldRequest {
  /** Embeddings */
  embeddings: number[][];
  /**
   * N Out
   * @default 2
   */
  n_out?: number;
  /** @default "TSNE" */
  alg?: ManifoldAlg;
  /**
   * Metric
   * @default "cosine"
   */
  metric?: string;
}

/** Match */
export interface Match {
  /**
   * Colname
   * @default ""
   */
  colname?: string;
  /**
   * Idx
   * @default ""
   */
  idx?: string;
  /**
   * Score
   * @default -1
   */
  score?: number;
  /**
   * Rank
   * @default -1
   */
  rank?: number;
}

/** MultimodalConfig */
export interface MultimodalConfig {
  /**
   * Encoding Model
   * @default "clip-ViT-B-32"
   */
  encoding_model?: string;
  /**
   * Image Vector Properties
   * @default ["dbo:thumbnail_embedding"]
   */
  image_vector_properties?: string[];
  /**
   * Image Properties
   * @default ["dbo:thumbnail"]
   */
  image_properties?: string[];
  /**
   * Image Types
   * @default ["dbo:Image"]
   */
  image_types?: string[];
}

/** NumberSubQuery */
export interface NumberSubQuery {
  /**
   * Type
   * @default "number"
   */
  type?: "number";
  /** Id */
  id?: string | null;
  /** Property Id */
  property_id?: string | null;
  /** Property Label */
  property_label?: string | null;
  /** Property Type */
  property_type?: string | null;
  /** Group By */
  group_by?: boolean | null;
  aggregate?: AggregateFunction | null;
  /**
   * Value
   * @default 0
   */
  value?: number;
  /** @default "greater" */
  operator?: AssistantNumberConstraintType;
}

/** Operation */
export interface Operation {
  operation: OperationType;
  /** Data */
  data:
    | AssistantLink
    | AssistantSubject
    | (
        | ({
            type: "boolean";
          } & BooleanSubQuery)
        | ({
            type: "date";
          } & DateSubQuery)
        | ({
            type: "image_prop";
          } & ImagePropSubQuery)
        | ({
            type: "instance_prop";
          } & InstancePropSubQuery)
        | ({
            type: "number";
          } & NumberSubQuery)
        | ({
            type: "query_prop";
          } & QueryPropSubQuery)
        | ({
            type: "string";
          } & StringSubQuery)
        | ({
            type: "subject";
          } & SubjectSubQuery)
        | ({
            type: "vector_sort";
          } & VectorSortSubQuery)
      );
  /** Subject Id */
  subject_id?: string | null;
}

/** Operations */
export interface Operations {
  /**
   * Operations
   * @default []
   */
  operations?: Operation[];
}

/** OutLink */
export interface OutLink {
  target?: RelationsFound;
  /**
   * Count
   * @default 0
   */
  count?: number;
  /** Instances */
  instances?: string[];
}

/**
 * ProgressiveConstraint
 * What a constraint modification restricts, for display.
 */
export interface ProgressiveConstraint {
  kind: ConstraintKind;
  /** Subject Id */
  subject_id: string;
  /** Property Id */
  property_id?: string | null;
  /** Property Label */
  property_label?: string | null;
  /** Value */
  value: string;
  /** Percentile */
  percentile?: number | null;
  /** Frequency */
  frequency?: number | null;
}

/** ProgressiveModification */
export interface ProgressiveModification {
  /** Id */
  id: string;
  /** @default "link" */
  kind?: ModificationKind;
  /**
   * Operations
   * @default []
   */
  operations?: Operation[];
  /** Count */
  count?: number | null;
  /** Label */
  label: string;
  /** Description */
  description?: string | null;
  details?: GraphDetails | null;
  constraint?: ProgressiveConstraint | null;
  /** Parent Id */
  parent_id?: string | null;
  /**
   * Depth
   * @default 1
   */
  depth?: number;
  /** Step Operations */
  step_operations?: Operation[] | null;
}

/**
 * ProgressiveRequest
 * A request of progressive discovery. Every candidate is counted unless a size is set:
 * the sizes below are optional limits, None for the configured default (itself None, i.e.
 * all candidates, unless the configuration sets one); a size samples that many candidates
 * with ``seed`` (never more than there are), keeping their enumeration order.
 */
export interface ProgressiveRequest {
  graph: QueryGraph;
  /** Sample Size */
  sample_size?: number | null;
  /** Subject Ids */
  subject_ids?: string[] | null;
  /** Seed */
  seed?: number | null;
  /** Count Subject */
  count_subject?: string | null;
  /** Count Limit */
  count_limit?: number | null;
  /** Sample Constraints */
  sample_constraints?: boolean | null;
  /** Constraint Sample Size */
  constraint_sample_size?: number | null;
  /** Numeric Percentiles */
  numeric_percentiles?: number[] | null;
  /** Categorical Samples */
  categorical_samples?: number | null;
  /**
   * Depth
   * @min 1
   * @default 1
   */
  depth?: number;
  /** Branching */
  branching?: number | null;
  /** Child Sample Size */
  child_sample_size?: number | null;
  /** Child Constraint Sample Size */
  child_constraint_sample_size?: number | null;
}

/** ProgressiveResult */
export interface ProgressiveResult {
  /** Base Count */
  base_count?: number | null;
  /** Candidate Count */
  candidate_count?: number | null;
  /** Count Limit */
  count_limit?: number | null;
  /** Count Subject */
  count_subject?: string | null;
  /** Seed */
  seed?: number | null;
  /** Constraint Candidate Count */
  constraint_candidate_count?: number | null;
  /**
   * Failed Constraints
   * @default []
   */
  failed_constraints?: string[];
  /**
   * Depth
   * @default 1
   */
  depth?: number;
  /**
   * Expanded Ids
   * @default []
   */
  expanded_ids?: string[];
  /**
   * Duplicate Count
   * @default 0
   */
  duplicate_count?: number;
  /** Query Count */
  query_count?: number | null;
  /** Query Budget */
  query_budget?: number | null;
  /**
   * Budget Exhausted
   * @default false
   */
  budget_exhausted?: boolean;
  /**
   * Modifications
   * @default []
   */
  modifications?: ProgressiveModification[];
}

/**
 * ProgressiveSettings
 * The progressive discovery limits the frontend panel needs (eval_config.ProgressiveConfig).
 */
export interface ProgressiveSettings {
  /** Default Sample Size */
  default_sample_size: number | null;
  /** Count Limit */
  count_limit: number;
  /** Sample Constraints */
  sample_constraints: boolean;
  /** Constraint Sample Size */
  constraint_sample_size: number | null;
  /** Numeric Percentiles */
  numeric_percentiles: number[];
  /** Categorical Samples */
  categorical_samples: number | null;
  /** Max Depth */
  max_depth: number;
  /** Default Branching */
  default_branching: number;
  /** Max Branching */
  max_branching: number;
  /** Child Sample Size */
  child_sample_size: number | null;
  /** Max Total Queries */
  max_total_queries: number;
}

/** Property */
export interface Property {
  /**
   * Property
   * @default ""
   */
  property?: string | null;
  /**
   * Label
   * @default ""
   */
  label?: string | null;
  /**
   * Values
   * @default []
   */
  values?: PropertyValue[];
}

/** PropertyValue */
export interface PropertyValue {
  /** Value */
  value: null;
  /** Label */
  label: string | null;
}

/** QueryGraph */
export interface QueryGraph {
  /**
   * Subjects
   * @default []
   */
  subjects?: AssistantSubject[];
  /**
   * Links
   * @default []
   */
  links?: AssistantLink[];
}

/** QueryIn */
export interface QueryIn {
  /** Query */
  query: string;
  /** Visual Query */
  visual_query?: string | null;
}

/** QueryProgress */
export interface QueryProgress {
  /** Id */
  id: string;
  /** Start Time */
  start_time: string;
  /**
   * Progress
   * @default 0
   */
  progress?: number;
  /** Max Steps */
  max_steps: number;
  /**
   * Message
   * @default ""
   */
  message?: string;
  /**
   * Relations Steps
   * @default []
   */
  relations_steps?: (
    | EntitiesRelations
    | Candidates
    | EnrichedEntitiesRelations
  )[];
  enriched_relations?: EnrichedEntitiesRelations | null;
}

/**
 * QueryPropSubQuery
 * Property of the subject that is selected (an output variable), not filtered.
 */
export interface QueryPropSubQuery {
  /**
   * Type
   * @default "query_prop"
   */
  type?: "query_prop";
  /** Id */
  id?: string | null;
  /** Property Id */
  property_id: string;
  /** Property Label */
  property_label?: string | null;
  /** Property Type */
  property_type?: string | null;
  /** Group By */
  group_by?: boolean | null;
  aggregate?: AggregateFunction | null;
  /** Optional */
  optional?: boolean | null;
}

/** QuerySessionState */
export interface QuerySessionState {
  /** Session Id */
  session_id: string;
  /** Config Id */
  config_id: string;
  /** Version */
  version: number;
  /**
   * Query
   * @default ""
   */
  query?: string;
  /** Visual Query */
  visual_query?: string | null;
  /** Created At */
  created_at: number;
  /** Updated At */
  updated_at: number;
  history: HistoryInfo;
}

/** QuerySessionSummary */
export interface QuerySessionSummary {
  /** Session Id */
  session_id: string;
  /** Created At */
  created_at: number;
  /** Updated At */
  updated_at: number;
  /** Query */
  query: string;
  /** History Entries */
  history_entries: number;
}

/** Relation */
export interface Relation {
  /** Entity */
  entity: string;
  /** Relation */
  relation: string;
  /** Target */
  target: string;
}

/** RelationsFound */
export interface RelationsFound {
  /**
   * Id
   * @default 0
   */
  id?: number;
  /** Path */
  path?: string[];
  /**
   * Subject Id
   * @default ""
   */
  subject_id?: string;
  /**
   * Text
   * @default ""
   */
  text?: string;
  /** Matches */
  matches?: Match[];
}

/** ResultAttribution */
export interface ResultAttribution {
  /** Topic Id */
  topic_id?: number | null;
  /** @default "topic" */
  type?: ResultAttributionType;
  /**
   * Score
   * @default 0
   */
  score?: number;
}

/** SparqlQuery */
export interface SparqlQuery {
  /** Query */
  query: string;
  /**
   * Limit
   * @default 25
   */
  limit?: number | null;
  /**
   * Skip
   * @default 0
   */
  skip?: number | null;
}

/** SparseOutLinks */
export interface SparseOutLinks {
  source?: RelationsFound;
  /** Targets */
  targets?: OutLink[];
}

/** StringSubQuery */
export interface StringSubQuery {
  /**
   * Type
   * @default "string"
   */
  type?: "string";
  /** Id */
  id?: string | null;
  /** Property Id */
  property_id?: string | null;
  /** Property Label */
  property_label?: string | null;
  /** Property Type */
  property_type?: string | null;
  /** Group By */
  group_by?: boolean | null;
  aggregate?: AggregateFunction | null;
  /**
   * Value
   * @default ""
   */
  value?: string;
  /** @default "contains" */
  operator?: AssistantStringConstraintType;
}

/** Subject */
export interface Subject {
  /** Subject Id */
  subject_id: string;
  /** Label */
  label: string;
  /**
   * Spos
   * @default {}
   */
  spos?: Record<string, Property>;
  /**
   * Subject Type
   * @default "class"
   */
  subject_type?: string;
  /**
   * Refcount
   * @default 0
   */
  refcount?: number;
  /**
   * Descendants
   * @default {}
   */
  descendants?: Record<string, Subject[]>;
  /**
   * Total Descendants
   * @default 0
   */
  total_descendants?: number;
  /**
   * Properties
   * @default {}
   */
  properties?: Record<string, Subject[]>;
  /**
   * Instance Count
   * @default 0
   */
  instance_count?: number;
}

/** SubjectLink */
export interface SubjectLink {
  /** Link Id */
  link_id: number;
  /** Label */
  label: string | null;
  /** From Id */
  from_id: string | null;
  /** Link Type */
  link_type: string;
  /** To Id */
  to_id: string | null;
  /** To Proptype */
  to_proptype: string | null;
  /** Property Id */
  property_id: string | null;
  from_subject: Subject | null;
  to_subject: Subject | null;
  /**
   * Instance Count
   * @default 0
   */
  instance_count?: number;
}

/** SubjectSubQuery */
export interface SubjectSubQuery {
  /**
   * Type
   * @default "subject"
   */
  type?: "subject";
  /** Id */
  id?: string | null;
  /** Property Id */
  property_id?: string | null;
  /** Property Label */
  property_label?: string | null;
  /** Property Type */
  property_type?: string | null;
  /** Group By */
  group_by?: boolean | null;
  aggregate?: AggregateFunction | null;
  /** Instance Id */
  instance_id?: string | null;
  /** Instance Label */
  instance_label?: string | null;
}

/** TableReduceRequest */
export interface TableReduceRequest {
  /** Values */
  values: (string | number | boolean | null)[][];
  /**
   * Algorithm
   * @default "umap"
   */
  algorithm?: string;
}

/** TableReduction */
export interface TableReduction {
  /** Coords */
  coords: (number[] | null)[];
  /** Used */
  used: boolean[];
  /** Ordered */
  ordered: boolean[];
}

/** Topic */
export interface Topic {
  /** Topic Id */
  topic_id: number;
  /** Sub Topics */
  sub_topics: Topic[];
  /** Parent Topic Id */
  parent_topic_id: number | null;
  /** Topic */
  topic: string;
  /** Count */
  count: number;
  /** Subjects Ids */
  subjects_ids: string[];
  /** Property Ids */
  property_ids: string[];
}

/** ValidationError */
export interface ValidationError {
  /** Location */
  loc: (string | number)[];
  /** Message */
  msg: string;
  /** Error Type */
  type: string;
  /** Input */
  input?: any;
  /** Context */
  ctx?: object;
}

/** VectorSortInputState */
export interface VectorSortInputState {
  /** Image */
  image?: string | null;
  /** Text */
  text?: string | null;
}

/** VectorSortSubQuery */
export interface VectorSortSubQuery {
  /**
   * Type
   * @default "vector_sort"
   */
  type?: "vector_sort";
  /** Id */
  id?: string | null;
  /** Property Id */
  property_id?: string | null;
  /** Property Label */
  property_label?: string | null;
  /** Property Type */
  property_type?: string | null;
  /** Group By */
  group_by?: boolean | null;
  aggregate?: AggregateFunction | null;
  /** @default "image" */
  modality?: VectorSortModality;
  /** @default "descending" */
  direction?: VectorSortDirection;
  /** @default "cosine" */
  distance?: VectorSortDistance;
  /** Vector */
  vector?: number[] | null;
  input_state?: VectorSortInputState;
}

import type {
  AxiosInstance,
  AxiosRequestConfig,
  AxiosResponse,
  HeadersDefaults,
  ResponseType,
} from "axios";
import axios from "axios";

export type QueryParamsType = Record<string | number, any>;

export interface FullRequestParams
  extends Omit<AxiosRequestConfig, "data" | "params" | "url" | "responseType"> {
  /** set parameter to `true` for call `securityWorker` for this request */
  secure?: boolean;
  /** request path */
  path: string;
  /** content type of request body */
  type?: ContentType;
  /** query params */
  query?: QueryParamsType;
  /** format of response (i.e. response.json() -> format: "json") */
  format?: ResponseType;
  /** request body */
  body?: unknown;
}

export type RequestParams = Omit<
  FullRequestParams,
  "body" | "method" | "query" | "path"
>;

export interface ApiConfig<SecurityDataType = unknown>
  extends Omit<AxiosRequestConfig, "data" | "cancelToken"> {
  securityWorker?: (
    securityData: SecurityDataType | null,
  ) => Promise<AxiosRequestConfig | void> | AxiosRequestConfig | void;
  secure?: boolean;
  format?: ResponseType;
}

export enum ContentType {
  Json = "application/json",
  JsonApi = "application/vnd.api+json",
  FormData = "multipart/form-data",
  UrlEncoded = "application/x-www-form-urlencoded",
  Text = "text/plain",
}

export class HttpClient<SecurityDataType = unknown> {
  public instance: AxiosInstance;
  private securityData: SecurityDataType | null = null;
  private securityWorker?: ApiConfig<SecurityDataType>["securityWorker"];
  private secure?: boolean;
  private format?: ResponseType;

  constructor({
    securityWorker,
    secure,
    format,
    ...axiosConfig
  }: ApiConfig<SecurityDataType> = {}) {
    this.instance = axios.create({
      ...axiosConfig,
      baseURL: axiosConfig.baseURL || "",
    });
    this.secure = secure;
    this.format = format;
    this.securityWorker = securityWorker;
  }

  public setSecurityData = (data: SecurityDataType | null) => {
    this.securityData = data;
  };

  protected mergeRequestParams(
    params1: AxiosRequestConfig,
    params2?: AxiosRequestConfig,
  ): AxiosRequestConfig {
    const method = params1.method || (params2 && params2.method);

    return {
      ...this.instance.defaults,
      ...params1,
      ...(params2 || {}),
      headers: {
        ...((method &&
          this.instance.defaults.headers[
            method.toLowerCase() as keyof HeadersDefaults
          ]) ||
          {}),
        ...(params1.headers || {}),
        ...((params2 && params2.headers) || {}),
      },
    };
  }

  protected stringifyFormItem(formItem: unknown) {
    if (typeof formItem === "object" && formItem !== null) {
      return JSON.stringify(formItem);
    } else {
      return `${formItem}`;
    }
  }

  protected createFormData(input: Record<string, unknown>): FormData {
    if (input instanceof FormData) {
      return input;
    }
    return Object.keys(input || {}).reduce((formData, key) => {
      const property = input[key];
      const propertyContent: any[] =
        property instanceof Array ? property : [property];

      for (const formItem of propertyContent) {
        const isFileType = formItem instanceof Blob || formItem instanceof File;
        formData.append(
          key,
          isFileType ? formItem : this.stringifyFormItem(formItem),
        );
      }

      return formData;
    }, new FormData());
  }

  public request = async <T = any, _E = any>({
    secure,
    path,
    type,
    query,
    format,
    body,
    ...params
  }: FullRequestParams): Promise<AxiosResponse<T>> => {
    const secureParams =
      ((typeof secure === "boolean" ? secure : this.secure) &&
        this.securityWorker &&
        (await this.securityWorker(this.securityData))) ||
      {};
    const requestParams = this.mergeRequestParams(params, secureParams);
    const responseFormat = format || this.format || undefined;

    if (
      type === ContentType.FormData &&
      body &&
      body !== null &&
      typeof body === "object"
    ) {
      body = this.createFormData(body as Record<string, unknown>);
    }

    if (
      type === ContentType.Text &&
      body &&
      body !== null &&
      typeof body !== "string"
    ) {
      body = JSON.stringify(body);
    }

    return this.instance.request({
      ...requestParams,
      headers: {
        ...(requestParams.headers || {}),
        ...(type ? { "Content-Type": type } : {}),
      },
      params: query,
      responseType: responseFormat,
      data: body,
      url: path,
    });
  };
}

/**
 * @title Ontology Provenance API (configuration scoped)
 * @version 0.1.0
 */
export class Api<
  SecurityDataType extends unknown,
> extends HttpClient<SecurityDataType> {
  sparql = {
    /**
     * No description
     *
     * @name SparqlQuerySparqlPost
     * @summary Sparql Query
     * @request POST:/sparql
     */
    sparqlQuerySparqlPost: (data: SparqlQuery, params: RequestParams = {}) =>
      this.request<Record<string, any>[], HTTPValidationError>({
        path: `/sparql`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name SparqlQueryGetSparqlGet
     * @summary Sparql Query Get
     * @request GET:/sparql
     */
    sparqlQueryGetSparqlGet: (
      query: {
        /** Query */
        query: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<Record<string, any>, HTTPValidationError>({
        path: `/sparql`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),
  };
  ontology = {
    /**
     * No description
     *
     * @name GetOntologyConfigOntologyConfigGet
     * @summary Get Ontology Config
     * @request GET:/ontology/config
     */
    getOntologyConfigOntologyConfigGet: (params: RequestParams = {}) =>
      this.request<ConfigCollection, any>({
        path: `/ontology/config`,
        method: "GET",
        format: "json",
        ...params,
      }),
  };
  management = {
    /**
     * No description
     *
     * @name LoadOntologyManagementOntologyPost
     * @summary Load Ontology
     * @request POST:/management/ontology
     */
    loadOntologyManagementOntologyPost: (
      data: BodyLoadOntologyManagementOntologyPost,
      params: RequestParams = {},
    ) =>
      this.request<any, HTTPValidationError>({
        path: `/management/ontology`,
        method: "POST",
        body: data,
        type: ContentType.FormData,
        format: "json",
        ...params,
      }),
  };
  topics = {
    /**
     * No description
     *
     * @name GetTopicsRootTopicsRootGet
     * @summary Get Topics Root
     * @request GET:/topics/root
     */
    getTopicsRootTopicsRootGet: (
      query?: {
        /**
         * Force Initialize
         * @default false
         */
        force_initialize?: boolean;
      },
      params: RequestParams = {},
    ) =>
      this.request<Topic, HTTPValidationError>({
        path: `/topics/root`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),
  };
  classes = {
    /**
     * No description
     *
     * @name GetLlmResultsClassesSearchLlmGet
     * @summary Get Llm Results
     * @request GET:/classes/search/llm
     */
    getLlmResultsClassesSearchLlmGet: (
      query?: {
        /**
         * Q
         * @default "working field of person"
         */
        q?: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<QueryProgress, HTTPValidationError>({
        path: `/classes/search/llm`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetLlmResultsRunningClassesSearchLlmRunningGet
     * @summary Get Llm Results Running
     * @request GET:/classes/search/llm/running
     */
    getLlmResultsRunningClassesSearchLlmRunningGet: (
      query: {
        /** Query Id */
        query_id: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<QueryProgress | null, HTTPValidationError>({
        path: `/classes/search/llm/running`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetLlmExamplesClassesSearchLlmExamplesGet
     * @summary Get Llm Examples
     * @request GET:/classes/search/llm/examples
     */
    getLlmExamplesClassesSearchLlmExamplesGet: (params: RequestParams = {}) =>
      this.request<EnrichedEntitiesRelations[], any>({
        path: `/classes/search/llm/examples`,
        method: "GET",
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name SearchClassesClassesSearchPost
     * @summary Search Classes
     * @request POST:/classes/search
     */
    searchClassesClassesSearchPost: (
      data: FuzzyQuery,
      params: RequestParams = {},
    ) =>
      this.request<FuzzyQueryResults, HTTPValidationError>({
        path: `/classes/search`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetAssistantResultsClassesSearchAssistantPost
     * @summary Get Assistant Results
     * @request POST:/classes/search/assistant
     */
    getAssistantResultsClassesSearchAssistantPost: (
      data: QueryGraph,
      query?: {
        /**
         * Q
         * @default "working field of person"
         */
        q?: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<Operations, HTTPValidationError>({
        path: `/classes/search/assistant`,
        method: "POST",
        query: query,
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetNamedInstanceClassesInstancesGet
     * @summary Get Named Instance
     * @request GET:/classes/instances
     */
    getNamedInstanceClassesInstancesGet: (
      query: {
        /** Cls */
        cls: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<Subject[], HTTPValidationError>({
        path: `/classes/instances`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetNamedInstanceSearchClassesInstancesSearchGet
     * @summary Get Named Instance Search
     * @request GET:/classes/instances/search
     */
    getNamedInstanceSearchClassesInstancesSearchGet: (
      query: {
        /** Cls */
        cls: string;
        /** Q */
        q?: string | null;
        /**
         * Limit
         * @default 10
         */
        limit?: number;
        /**
         * Skip
         * @default 0
         */
        skip?: number;
      },
      params: RequestParams = {},
    ) =>
      this.request<Instance[], HTTPValidationError>({
        path: `/classes/instances/search`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetNamedInstancePropertiesClassesInstancesPropertiesGet
     * @summary Get Named Instance Properties
     * @request GET:/classes/instances/properties
     */
    getNamedInstancePropertiesClassesInstancesPropertiesGet: (
      query: {
        /** Instance Id */
        instance_id: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<Record<string, Property>, HTTPValidationError>({
        path: `/classes/instances/properties`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetOutlinksClassesOutlinksGet
     * @summary Get Outlinks
     * @request GET:/classes/outlinks
     */
    getOutlinksClassesOutlinksGet: (
      query: {
        /** Subject Id */
        subject_id: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<SparseOutLinks, HTTPValidationError>({
        path: `/classes/outlinks`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetSubjectClassesSubjectsGet
     * @summary Get Subject
     * @request GET:/classes/subjects
     */
    getSubjectClassesSubjectsGet: (
      query: {
        /** Subject Id */
        subject_id: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<Subject | null, HTTPValidationError>({
        path: `/classes/subjects`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetLinkClassesLinksGet
     * @summary Get Link
     * @request GET:/classes/links
     */
    getLinkClassesLinksGet: (
      query: {
        /** Link Id */
        link_id: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<SubjectLink | null, HTTPValidationError>({
        path: `/classes/links`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetRelationsClassesRelationsGet
     * @summary Get Relations
     * @request GET:/classes/relations
     */
    getRelationsClassesRelationsGet: (
      query?: {
        /** Q */
        q?: string | null;
        /** From Id */
        from_id?: string | null;
        /** To Id */
        to_id?: string | null;
      },
      params: RequestParams = {},
    ) =>
      this.request<SubjectLink[], HTTPValidationError>({
        path: `/classes/relations`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetFullClassesClassesFullGet
     * @summary Get Full Classes
     * @request GET:/classes/full
     */
    getFullClassesClassesFullGet: (params: RequestParams = {}) =>
      this.request<Subject[], any>({
        path: `/classes/full`,
        method: "GET",
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetRootClassesClassesRootsGet
     * @summary Get Root Classes
     * @request GET:/classes/roots
     */
    getRootClassesClassesRootsGet: (params: RequestParams = {}) =>
      this.request<Subject[], any>({
        path: `/classes/roots`,
        method: "GET",
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetClassClassesSubclassesGet
     * @summary Get Class
     * @request GET:/classes/subclasses
     */
    getClassClassesSubclassesGet: (
      query: {
        /** Cls */
        cls: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<Subject[], HTTPValidationError>({
        path: `/classes/subclasses`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetClassSearchClassesSubclassesSearchPost
     * @summary Get Class Search
     * @request POST:/classes/subclasses/search
     */
    getClassSearchClassesSubclassesSearchPost: (
      data: FuzzyQuery,
      params: RequestParams = {},
    ) =>
      this.request<FuzzyQueryResults, HTTPValidationError>({
        path: `/classes/subclasses/search`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name GetMostGenericsClassesParentsMostGenericPost
     * @summary Get Most Generics
     * @request POST:/classes/parents/most_generic
     */
    getMostGenericsClassesParentsMostGenericPost: (
      data: GeneralizationQuery,
      params: RequestParams = {},
    ) =>
      this.request<Subject, HTTPValidationError>({
        path: `/classes/parents/most_generic`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),
  };
  nlp = {
    /**
     * No description
     *
     * @name NlpEmbeddingsNlpEmbeddingsGet
     * @summary Nlp Embeddings
     * @request GET:/nlp/embeddings
     */
    nlpEmbeddingsNlpEmbeddingsGet: (
      query: {
        /** Query */
        query: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<Record<string, any>, HTTPValidationError>({
        path: `/nlp/embeddings`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name NlpEmbeddingsClosestNlpEmbeddingsClosestPost
     * @summary Nlp Embeddings Closest
     * @request POST:/nlp/embeddings/closest
     */
    nlpEmbeddingsClosestNlpEmbeddingsClosestPost: (
      data: ClosestRequest,
      params: RequestParams = {},
    ) =>
      this.request<ClosestResponse[], HTTPValidationError>({
        path: `/nlp/embeddings/closest`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name NlpEmbeddingsManifoldNlpEmbeddingsManifoldPost
     * @summary Nlp Embeddings Manifold
     * @request POST:/nlp/embeddings/manifold
     */
    nlpEmbeddingsManifoldNlpEmbeddingsManifoldPost: (
      data: ManifoldRequest,
      params: RequestParams = {},
    ) =>
      this.request<number[][], HTTPValidationError>({
        path: `/nlp/embeddings/manifold`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),
  };
  search = {
    /**
     * No description
     *
     * @name EncodeTextSearchEncodeTextPost
     * @summary Encode Text
     * @request POST:/search/encode/text
     */
    encodeTextSearchEncodeTextPost: (
      data: string,
      params: RequestParams = {},
    ) =>
      this.request<DataTensorResp, HTTPValidationError>({
        path: `/search/encode/text`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name EncodeImageSearchEncodeImagePost
     * @summary Encode Image
     * @request POST:/search/encode/image
     */
    encodeImageSearchEncodeImagePost: (
      data: string,
      params: RequestParams = {},
    ) =>
      this.request<DataTensorResp, HTTPValidationError>({
        path: `/search/encode/image`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * @description 2D coordinates (`dim_reduced`) of the target tensors of the query's results. The results of the `compare` queries are reduced in the same fit (records tagged by `query_index`, 0 for `query`, i + 1 for compare[i]), e.g. for the previous query of a difference view.
     *
     * @name DimReduceSearchDimReducePost
     * @summary Dim Reduce
     * @request POST:/search/dim-reduce
     */
    dimReduceSearchDimReducePost: (
      data: BodyDimReduceSearchDimReducePost,
      params: RequestParams = {},
    ) =>
      this.request<Record<string, any>[], HTTPValidationError>({
        path: `/search/dim-reduce`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * @description 2D projection of the instances of a subject by attributes selected in the graph (explorative/attribute_features.py). Each attribute's values are fetched per instance in the context of the graph (assistant/progressive/attributes.py), so instances lacking some attributes are kept (their values imputed) and multi-valued attributes do not multiply the points. Instances without any attribute value are left out.
     *
     * @name DimReduceAttributesSearchDimReduceAttributesPost
     * @summary Dim Reduce Attributes
     * @request POST:/search/dim-reduce/attributes
     */
    dimReduceAttributesSearchDimReduceAttributesPost: (
      data: AttributeReduceRequest,
      params: RequestParams = {},
    ) =>
      this.request<AttributeReduction, HTTPValidationError>({
        path: `/search/dim-reduce/attributes`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * @description 2D projection of result rows by their attribute values (one value per cell), with the features of the attribute projection (explorative/attribute_features.py). For results whose rows are not instances of one subject, e.g. the groups of an aggregate query.
     *
     * @name DimReduceTableSearchDimReduceTablePost
     * @summary Dim Reduce Table
     * @request POST:/search/dim-reduce/table
     */
    dimReduceTableSearchDimReduceTablePost: (
      data: TableReduceRequest,
      params: RequestParams = {},
    ) =>
      this.request<TableReduction, HTTPValidationError>({
        path: `/search/dim-reduce/table`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name WikimediaProxySearchWikimediaProxyGet
     * @summary Wikimedia Proxy
     * @request GET:/search/wikimedia/proxy
     */
    wikimediaProxySearchWikimediaProxyGet: (
      query: {
        /** Url */
        url: string;
      },
      params: RequestParams = {},
    ) =>
      this.request<any, HTTPValidationError>({
        path: `/search/wikimedia/proxy`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),
  };
  progressive = {
    /**
     * No description
     *
     * @name SampleModificationsProgressiveSamplePost
     * @summary Sample Modifications
     * @request POST:/progressive/sample
     */
    sampleModificationsProgressiveSamplePost: (
      data: ProgressiveRequest,
      params: RequestParams = {},
    ) =>
      this.request<ProgressiveResult, HTTPValidationError>({
        path: `/progressive/sample`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),
  };
  clusters = {
    /**
     * No description
     *
     * @name SuggestClustersSuggestPost
     * @summary Suggest
     * @request POST:/clusters/suggest
     */
    suggestClustersSuggestPost: (
      data: ClusterSuggestRequest,
      params: RequestParams = {},
    ) =>
      this.request<ClusterSuggestion, HTTPValidationError>({
        path: `/clusters/suggest`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @name SearchClustersSearchPost
     * @summary Search
     * @request POST:/clusters/search
     */
    searchClustersSearchPost: (
      data: ClusterSearchRequest,
      params: RequestParams = {},
    ) =>
      this.request<ClusterSearchResult, HTTPValidationError>({
        path: `/clusters/search`,
        method: "POST",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),
  };
  querySessions = {
    /**
     * @description Summaries of the given sessions that exist, most recently changed first. Only sessions the client names: the ids are the access to the sessions, so no client can list those of others (the frontend keeps the ids of its own sessions in the browser).
     *
     * @tags query-sessions
     * @name ListQuerySessionsQuerySessionsGet
     * @summary List Query Sessions
     * @request GET:/query-sessions
     */
    listQuerySessionsQuerySessionsGet: (
      query?: {
        /**
         * Ids
         * ids of the sessions to summarise
         * @maxItems 100
         * @default []
         */
        ids?: string[];
      },
      params: RequestParams = {},
    ) =>
      this.request<QuerySessionSummary[], HTTPValidationError>({
        path: `/query-sessions`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @tags query-sessions
     * @name GetQuerySessionQuerySessionsSessionIdGet
     * @summary Get Query Session
     * @request GET:/query-sessions/{session_id}
     */
    getQuerySessionQuerySessionsSessionIdGet: (
      sessionId: string,
      query?: {
        /**
         * Create
         * create an unknown session (else 404)
         * @default true
         */
        create?: boolean;
      },
      params: RequestParams = {},
    ) =>
      this.request<QuerySessionState, HTTPValidationError>({
        path: `/query-sessions/${sessionId}`,
        method: "GET",
        query: query,
        format: "json",
        ...params,
      }),

    /**
     * No description
     *
     * @tags query-sessions
     * @name PutQuerySessionQueryQuerySessionsSessionIdQueryPut
     * @summary Put Query Session Query
     * @request PUT:/query-sessions/{session_id}/query
     */
    putQuerySessionQueryQuerySessionsSessionIdQueryPut: (
      sessionId: string,
      data: QueryIn,
      params: RequestParams = {},
    ) =>
      this.request<QuerySessionState, HTTPValidationError>({
        path: `/query-sessions/${sessionId}/query`,
        method: "PUT",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),

    /**
     * @description The edit history of the query, oldest first, with the server's timestamps.
     *
     * @tags query-sessions
     * @name GetQuerySessionHistoryQuerySessionsSessionIdHistoryGet
     * @summary Get Query Session History
     * @request GET:/query-sessions/{session_id}/history
     */
    getQuerySessionHistoryQuerySessionsSessionIdHistoryGet: (
      sessionId: string,
      params: RequestParams = {},
    ) =>
      this.request<HistoryRecord[], HTTPValidationError>({
        path: `/query-sessions/${sessionId}/history`,
        method: "GET",
        format: "json",
        ...params,
      }),

    /**
     * @description Add, replace (same ``timestamp``) or remove entries of the edit history (saved with the session).
     *
     * @tags query-sessions
     * @name PatchQuerySessionHistoryQuerySessionsSessionIdHistoryPatch
     * @summary Patch Query Session History
     * @request PATCH:/query-sessions/{session_id}/history
     */
    patchQuerySessionHistoryQuerySessionsSessionIdHistoryPatch: (
      sessionId: string,
      data: HistoryUpdate,
      params: RequestParams = {},
    ) =>
      this.request<HistoryInfo, HTTPValidationError>({
        path: `/query-sessions/${sessionId}/history`,
        method: "PATCH",
        body: data,
        type: ContentType.Json,
        format: "json",
        ...params,
      }),
  };
}
