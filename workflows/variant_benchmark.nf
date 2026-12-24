nextflow.enable.dsl = 2

include {
    validate_enum_value ;
    get_enum_valid_values
} from '../modules/utils'

// Variant concordance analysis engine enum
enum VariantConcordanceEngine {
    happy,
    sompy,
    truvari,
    wittyer,
}

// Diagnostic metrics enum
enum DiagnosticMetrics {
    concordance,
    sensitivity,
    precision,
    f1_score,
}

// Concordance TP method enum
enum ConcordanceTPMethod {
    truth,
    query,
    min,
}

// hap.py engine enum
enum HappyEngine {
    vcfeval,
    xcmp,
    scmp_distance,
    scmp_somatic,
}

// Confidence interval method enum
enum ConfidenceIntervalMethod {
    agresti_coull,
    beta,
    binom_test,
    jeffreys,
    normal,
    wilson,
}

def genome_reference(engine, genome_ref) {
    if (engine == 'wittyer') {
        return null
    }
    if (!genome_ref) {
        throw new IllegalArgumentException("genome_ref parameter is required for ${engine} engine")
    }
    def reference = file(genome_ref)
    if (!reference.exists()) {
        throw new IllegalArgumentException("Invalid 'genome_ref': ${genome_ref}. " + "File does not exist.")
    }
    return reference
}

// Function to validate engine selection
def validate_engine_selection(engine) {
    validate_enum_value([engine], VariantConcordanceEngine)
}

// Function to validate diagnostic metrics selection
def validate_metrics_selection(metrics) {
    validate_enum_value(metrics.split(' '), DiagnosticMetrics)
}

// Function to validate hap.py engine selection
def validate_happy_engine(engine) {
    if (engine.contains('_')) {
        throw new IllegalArgumentException("Invalid 'happy_engine': ${engine}. " + "Engine name cannot contain underscores. " + "Valid options are: ${get_enum_valid_values(HappyEngine).join(', ')}")
    }
    def normalized_engine = engine.replace('-', '_')
    validate_enum_value([normalized_engine], HappyEngine)
}

// Function to validate TP method selection
def validate_tp_method(tp) {
    validate_enum_value([tp], ConcordanceTPMethod)
}

// Function to validate confidence interval method
def validate_ci_method(method) {
    validate_enum_value([method], ConfidenceIntervalMethod)
}

def validate_happy_inputs(files, engine, happy_options) {
    files
        .findAll { _name, path -> path }
        .each { name, path ->
            if (engine != 'happy') {
                throw new IllegalArgumentException("'${name}' requires 'variant_benchmark_engine' happy, not ${engine}.")
            }
            if (!file(path).isFile()) {
                throw new IllegalArgumentException("Invalid '${name}': ${path}. File does not exist.")
            }
        }
    if (files.stratification_tsv && happy_options =~ /(^|\s)--no-write-counts(\s|$)/) {
        throw new IllegalArgumentException("'stratification_tsv' cannot be used with '--no-write-counts' in 'happy_options', which stops hap.py writing per-stratum counts.")
    }
    if (files.sample_sex_csv && happy_options =~ /(^|\s)--gender(\s|=|$)/) {
        throw new IllegalArgumentException("'sample_sex_csv' cannot be used with '--gender' in 'happy_options'.")
    }
}

include { prepare_variant_benchmark_inputs } from '../subworkflows/prepare_variant_benchmark_inputs'
include { variant_benchmark_workflow } from '../subworkflows/variant_benchmark'

workflow variant_benchmark {
    validate_engine_selection(params.variant_benchmark_engine)
    validate_metrics_selection(params.diagnostic_metrics)
    validate_happy_engine(params.happy_engine)
    validate_tp_method(params.concordance_tp)
    validate_ci_method(params.ci_method)
    validate_happy_inputs([stratification_tsv: params.stratification_tsv, confident_regions_csv: params.confident_regions_csv, sample_sex_csv: params.sample_sex_csv], params.variant_benchmark_engine, params.happy_options)
    def reference = genome_reference(params.variant_benchmark_engine, params.genome_ref)
    def variant_benchmark_inputs = prepare_variant_benchmark_inputs()
    variant_benchmark_workflow(
        reference,
        variant_benchmark_inputs.vcf_pairs,
        variant_benchmark_inputs.vcf_tbi_pairs,
        variant_benchmark_inputs.curated_vcf_pairs,
        variant_benchmark_inputs.curated_vcf_tbi_pairs,
    )
}
