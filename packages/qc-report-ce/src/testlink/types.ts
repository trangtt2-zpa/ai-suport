export type TargetEnvironment = "QC" | "STG" | "PRD";
export type ChecklistKey = "sbqcFeature" | "stagingFeature" | "productionUat";

export interface EnvironmentConfig {
  buildCode: TargetEnvironment;
  checklistKey: ChecklistKey;
  checklistLabel: string;
  checklistSelector: string;
  outputStatusKey: "sbqcStatus" | "stagingStatus" | "productionStatus";
}

export const ENVIRONMENT_CONFIG: Record<TargetEnvironment, EnvironmentConfig> = {
  QC: {
    buildCode: "QC",
    checklistKey: "sbqcFeature",
    checklistLabel: "SBQC Status",
    checklistSelector: "#sbqcFeatureStatus",
    outputStatusKey: "sbqcStatus",
  },
  STG: {
    buildCode: "STG",
    checklistKey: "stagingFeature",
    checklistLabel: "Staging Status",
    checklistSelector: "#stgFeatureStatus",
    outputStatusKey: "stagingStatus",
  },
  PRD: {
    buildCode: "PRD",
    checklistKey: "productionUat",
    checklistLabel: "Production Status",
    checklistSelector: "#prdUatStatus",
    outputStatusKey: "productionStatus",
  },
};

export interface TestCaseRef {
  title: string;
  internalId: string;
  externalId?: string;
  versionId?: string;
}

export interface ReportExecution {
  testcase?: { name?: string };
  status?: string;
  environment?: { build?: { id?: number; name?: string } };
  testplan?: { id?: number };
}

export interface ReportTestCase {
  testcase?: {
    internalId?: number;
    externalId?: number;
    version?: number;
    name?: string;
  };
  platformExecutions?: Record<string, ReportExecution>;
}

export interface TestReport {
  checklist?: {
    sbqcFeature?: { status?: string };
    stagingFeature?: { status?: string };
    productionUat?: { status?: string };
  };
  testedBy?: { isFound?: boolean };
  testMatrix?: ReportTestCase[];
  testEnvionments?: Record<
    string,
    Record<string, Record<string, Record<string, ReportExecution[]>>>
  >;
}
