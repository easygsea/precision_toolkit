nextflow.enable.dsl = 2

include { variant_benchmark } from './workflows/variant_benchmark'
include { signal_correlation } from './workflows/signal_correlation'
include { target_evaluation } from './workflows/target_evaluation'

def helpMessage() {
    log.info(
        """
    =========================
    Clinical Validation Tools
    =========================

    ====================
    Quick Start Guide
    ====================

    Basic Usage:
        nextflow run main.nf --workflows variant_benchmark,signal_correlation [options]

    ====================
    Workflow Overview
    ====================
    Available Workflows:
        variant_benchmark    Run variant benchmark diagnostic metrics (concordance, sensitivity, precision, f1_score)
        signal_correlation   Run signal (e.g. VAF, log-ratio) correlation analysis
        target_evaluation    Run target evaluation to generate per-base coverage, MAPQ, and BASEQ metrics for target space

    ====================
    Detailed Usage
    ====================
    General Parameters
        --output_dir        Directory or path in which to output results (default: "output_precision_toolkit"). If specified directory does not exist, it will be created locally or at the path specified
        --genome_ref        Provide reference genome when indicated by workflow docs (eg. for CRAM file expansion; default: null)
        --decimals          Number of decimal places (default: 2)
        --color_palette     Color palette to use for plotting (e.g., 'colorblind', 'tab10', 'bright')

    Variant Benchmark (Diagnostic Metrics) Workflow:
        Mandatory Parameters:
            --truth_dir   Directory containing truth VCF files (must be named as <sample>.truth.vcf or <sample>.truth.vcf.gz)
            --query_dir   Directory containing query VCF files (must be named as <sample>.query.vcf or <sample>.query.vcf.gz)
            --variant_benchmark_engine  Analysis engine: 'happy', 'sompy', 'truvari', or 'wittyer' (default: happy)
            --genome_ref  Required for happy and truvari: Reference genome FASTA

        Optional Parameters:
            --diagnostic_metrics     Diagnostic metrics to calculate (default: 'concordance sensitivity precision f1_score'). Multiple values must be passed as a quoted space-separated list. F1 score does not have a confidence interval.
            --output_dir             Base output directory (default: output_precision_toolkit)
            --variant_benchmark_subdir  Subdirectory for variant benchmark results (default: variant_benchmark)
            --happy_engine           hap.py engine to use (default: vcfeval) Options: vcfeval, xcmp, scmp-distance, scmp-somatic. Note: vcfeval mode only evaluates PASS variants.
            --happy_options          Additional hap.py options (default: '--write-vcf --write-counts'). Must quote the string and use = to assign the value.
            --stratification_tsv     hap.py only: stratum name and BED path TSV for per-stratum hap.py metrics (default: off)
            --skip_strata_summary    Skip the stratified Excel summary (flag)
            --confident_regions_csv  hap.py only: 'sample,bed' CSV of confident regions passed to hap.py -f (default: off)
            --sample_sex_csv         hap.py only: 'sample,sex' CSV of male, female, auto or none passed to hap.py --gender (default: off)
            --sompy_options          Additional som.py options (default: '--include-nonpass'). Must quote the string and use = to assign the value.
            --truvari_bench_options  Additional Truvari bench options (default: '--refdist 5000 --chunksize 10000 --sizemax -1'). Must quote the string and use = to assign the value.
            --enable_refine          Run Truvari refine after Truvari bench (flag)
            --truvari_refine_options Additional Truvari refine options (default: '--use-original-vcfs'). Must quote the string and use = to assign the value.
            --wittyer_options        Additional witty.er options (default: auto-generated from parameters below). Must quote the string and use = to assign the value.
            --evaluationMode         witty.er parameter: Evaluation mode (default: CrossTypeAndSimpleCounting) Options: CrossTypeAndSimpleCounting, SimpleCounting, GenotypeMatching
            --includedFilters        witty.er parameter: Comma separated list. Only variants contain these filters will be considered. Empty string ('') will include all filters (default: '')
            --percentDistance        witty.er parameter: Maximum allowed distance between truth and query boundaries as fraction of SV length (default: 0.3)
            --bpDistance             witty.er parameter: Maximum allowed distance between truth and query boundaries in base pairs (default: 5000)
            --spurious_variants_vcf  VCF file containing spurious variants to exclude
            --collapse               Collapse option for bcftools isec (default: 'none')
            --skip_raw               Skip raw analysis (only available when spurious_variants_vcf is provided) (flag)
            --concordance_tp         Method for defining TP in concordance calculation
                                     Available options:
                                     - 'truth': Use truth set's TP count
                                     - 'query': Use query set's TP count
                                     - 'min': Use minimum of truth and query TP counts (default)
            --decimals               Number of decimal places in rendered output (default: 2)
            --ci_method              Confidence interval method (default: wilson) Options: agresti_coull, beta, binom_test, jeffreys, normal, wilson
            --ci_level               Confidence level for confidence intervals (default: 0.95)
            --include_all_data_csv   Option to output compiled csv for data wrangling/plotting (flag)

    Signal Correlation Workflow:
        Mandatory Parameters:
            --truth_dir       Directory containing truth VCF files (must be named as <sample>.truth.vcf or <sample>.truth.vcf.gz)
            --query_dir       Directory containing query VCF files (must be named as <sample>.query.vcf or <sample>.query.vcf.gz)
            --truth_signal    Signal name from the truth VCF files e.g. VAF AF LR
            --query_signal    Signal name from the query VCF files e.g. VAF AF LR

        Optional Parameters:
            --spurious_variants_vcf  VCF file containing spurious variants to exclude
            --collapse               Collapse option for bcftools isec (default: 'none')
            --xlim            x-axis limits for the figure (default: "", auto-fit). Example usage: --xlim="0 1"
            --ylim            y-axis limits for the figure (default: "", auto-fit). Example usage: --ylim="0 1"
            --show_regression Whether to show the regression line and equation (default: false)
            --color_source    Column to use for coloring ('', 'truth', 'query', or 'run') (default: '')
            --run_pattern     If color_source is 'run', regex pattern to extract run name for coloring (default: '')

    Target Evaluation Workflow:
        Mandatory Parameters:
            --aligned_files                 Glob expression matching one or more bam/cram file paths. Any non-bam/cram
                                            files are ignored. If any cram provided, also provide --genome-ref for
                                            expansion. Example usage: 'path/to/dir/*.{bam,cram,bai}'
            --targets_bed                   BED file of genomic targets

        Optional Parameters:
            --target_evaluation_subdir      Subdirectory for target evaluation results (default: target_evaluation)
            --output_raw_mpileup            Flag to output raw/un-parsed mpileup file (note that this file is large)
            --normalize_coverage            If set, coverage across the targets bed for every sample is normalized and scaled to center on this value
            --normalization_method          Center each sample's 'mean' or 'median' coverage on --normalize_coverage (default: mean)
            --genome_ref                    Reference genome for CRAM files. CRAM files skipped if not provided
            --visualize                     Flag to generate per-target plots for all input files per stat
            --separate_plots                Flag to separate plots for metrics when generating visualizations for regions failing to meet threshold

        Fine-Tuning Parameters:
            --cohort_percent_library_fail_threshold Maximum tolerable percentage of libraries failing at a base for cohort-level PASS per base (default: 0.25)
            --coverage_threshold                    Minimum acceptable coverage per base (default: 25)
            --baseq_threshold                       Minimum passing per-base BASEQ percentile score (default: 30)
            --mapq_threshold                        Minimum passing per-base MAPQ percentile score (default: 30)
            --read_fail_tolerance                   Percentile for per-base BASEQ and MAPQ, expressed as a fraction (default: 0.25, the 25th percentile)
            --target_fail_tolerance                 Maximum tolerable percentage of bases failed for target-level PASS per sample (default: 0.25)
            --tract_gap_tolerance                   Maximum gap tolerance between fail regions when building tracts (default: 2)
            --min_bq_per_read.coverage_analysis     Minimum BASEQ for read to be included in coverage count at each position (default: 10)
            --min_bq_per_read.mapq_analysis         Minimum BASEQ for read to be included in MAPQ analysis at each position (default: 10)
            --min_bq_per_read.baseq_analysis        Minimum BASEQ for read to be included in BASEQ analysis at each position (default: 0)
            --min_mq_per_read.coverage_analysis     Minimum MAPQ for read to be included in coverage count at each position (default: 1)
            --min_mq_per_read.mapq_analysis         Minimum MAPQ for read to be included in MAPQ analysis at each position (default: 0)
            --min_mq_per_read.baseq_analysis        Minimum MAPQ for read to be included in BASEQ analysis at each position (default: 1)

    ====================
    Resource Management
    ====================
    Resource Adjustment:
        --max_cpus <num_cpus>               # Maximum CPUs per task, and hap.py's CPUs on SLURM (default: 8)
        --max_memory <memory_size>          # Maximum memory per task, and hap.py's memory on SLURM (default: 32GB)
        --max_hours <duration>              # Maximum time per task (default: 12h)

    SLURM Execution:
        -profile slurm                      # Enable SLURM execution
        --slurm_account <account_name>      # Optional billing/project account charged for job usage (not your login)
        --slurm_queue <queue_name>          # Optional SLURM partition (default: cluster setting)

    ====================
    Example Commands
    ====================
    Variant Benchmark with Signal Correlation:
        nextflow run main.nf --workflows variant_benchmark,signal_correlation \\
            --truth_dir truth_vcfs/ \\
            --query_dir query_vcfs/ \\
            --variant_benchmark_engine happy \\
            --truth_signal VAF \\
            --query_signal AF \\
            --xlim "0 1" \\
            --ylim "0 1" \\
            --output_dir output_precision_toolkit

    Variant Benchmark with Spurious Variant Exclusion and hap.py options:
        nextflow run main.nf --workflows variant_benchmark \\
            --truth_dir truth_vcfs/ \\
            --query_dir query_vcfs/ \\
            --variant_benchmark_engine happy \\
            --spurious_variants_vcf spurious_variants.vcf.gz \\
            --collapse both \\
            --happy_options="--write-vcf --write-counts" \\
            --output_dir output_precision_toolkit

    Local Execution with Custom Resources:
        nextflow run main.nf \\
            --max_cpus 8 \\
            --max_memory 32.GB \\
            --workflows variant_benchmark \\
            --truth_dir truth_vcfs/ \\
            --query_dir query_vcfs/

    SLURM Execution:
        nextflow run main.nf -profile slurm \\
            --max_cpus 8 \\
            --max_memory 32.GB \\
            --workflows variant_benchmark \\
            --truth_dir truth_vcfs/ \\
            --query_dir query_vcfs/

    ====================
    Output Structure
    ====================
    <output_dir>/
    └── <variant_benchmark_engine>/
        ├── raw/            # Raw engine reports
        │   ├── happy/      # hap.py raw reports if using happy engine
        │   ├── sompy/      # som.py raw reports if using sompy engine
        │   │   ├── scratch_sompy/ # scratch reports detailing TP/FN/FP calls
        │   └── wittyer/    # witty.er raw reports if using wittyer engine
        │       ├── sample1/
        │       └── sample2/
        ├── curated/        # Curated engine reports (after spurious variant filtering)
        │   ├── happy/      # hap.py curated reports if using happy engine
        │   ├── sompy/      # som.py curated reports if using sompy engine
        │   │   ├── scratch_sompy/ # scratch reports detailing TP/FN/FP calls
        │   └── wittyer/    # witty.er curated reports if using wittyer engine
        │       ├── sample1/
        │       └── sample2/
        ├── diagnostic_metrics_happy_raw_concordance.csv     # Raw variant concordance in CSV
        ├── diagnostic_metrics_happy_curated_concordance.csv # Curated variant concordance in CSV
        ├── diagnostic_metrics_happy_raw_sensitivity.csv     # Raw sensitivity in CSV
        ├── diagnostic_metrics_happy_curated_sensitivity.csv # Curated sensitivity in CSV
        ├── diagnostic_metrics_happy_raw_precision.csv       # Raw precision in CSV
        ├── diagnostic_metrics_happy_curated_precision.csv   # Curated precision in CSV
        ├── diagnostic_metrics_happy_combined.md             # Combined raw/curated diagnostic metrics in Markdown
        └── diagnostic_metrics_happy_combined.docx           # Combined raw/curated diagnostic metrics in Word
    """.stripIndent()
    )
}

workflow {

    main:
    if (!params.workflows) {
        helpMessage()
        exit(0)
    }
    else {
        def workflowList = params.workflows.tokenize(',').collect { w -> w.trim() }
        def validWorkflows = ['variant_benchmark', 'signal_correlation', 'target_evaluation']

        def invalidWorkflows = workflowList - validWorkflows
        if (invalidWorkflows) {
            error("Unknown workflow(s): ${invalidWorkflows.join(', ')}. Valid options are: ${validWorkflows.join(', ')}")
        }

        if ('variant_benchmark' in workflowList) {
            variant_benchmark()
        }
        if ('signal_correlation' in workflowList) {
            signal_correlation()
        }
        if ('target_evaluation' in workflowList) {
            target_evaluation()
        }
    }

    onComplete:
    log.info(
        """
        ========================================
        Precision Toolkit Analysis Complete!
        ========================================
        Command line    : ${workflow.commandLine}
        Completed at    : ${workflow.complete}
        Duration        : ${workflow.duration}
        Success         : ${workflow.success}
        Exit status     : ${workflow.exitStatus}
        Work directory  : ${workflow.workDir}
        Output directory: ${params.output_dir}
        """.stripIndent()
    )

    if (!workflow.success) {
        log.error("Pipeline failed! Check the logs for details.")
    }
}
