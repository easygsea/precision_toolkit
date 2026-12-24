process run_happy {
    label "dynamic_resource"
    tag "${sample_name}"
    publishDir { "${params.output_dir}${output_dir ? '/' + output_dir : ''}/happy" }, mode: 'copy'

    input:
    tuple val(sample_name), path(truth_vcf), path(query_vcf), path(confident_regions, stageAs: 'confident_regions/*'), val(sex)
    path genome_ref
    path genome_fai
    val happy_engine
    val happy_options
    val output_dir
    val label
    path stratification_beds, stageAs: 'stratification_beds/?/*'
    val stratification_index

    output:
    path ("${sample_name}.${label}.summary.csv"), emit: happy_summary
    path ("${sample_name}.${label}.extended.csv"), optional: !params.stratification_tsv, emit: happy_extended
    path ("${sample_name}*"), emit: happy_outputs

    script:
    def write_index = stratification_index ? "printf '%s' ${shell_quote(stratification_index)} > stratification.tsv" : ''
    def stratification = stratification_index ? '--stratification stratification.tsv' : ''
    def false_positives = confident_regions ? "-f ${shell_quote(confident_regions)}" : ''
    def gender = sex ? "--gender ${sex}" : ''
    def threads = happy_options =~ /(^|\s)--threads(\s|=|$)/ ? '' : "--threads ${task.cpus}"
    def rtg_mem = task.memory ? "export RTG_MEM=${(task.memory.toMega() * 0.75) as Integer}m" : ''
    """
    export HGREF="${genome_ref}"
    ${rtg_mem}
    mkdir -p scratch_happy
    ${write_index}

    /opt/hap.py/bin/hap.py \
    "${truth_vcf}" \
    "${query_vcf}" \
    -r "${genome_ref}" \
    -o "${sample_name}.${label}" \
    --engine=${happy_engine} \
    --scratch-prefix scratch_happy \
    ${threads} ${happy_options} ${stratification} ${false_positives} ${gender}
    """
}

process summarise_strata {
    tag "${label}"
    // The report is informational: a failure warns instead of stopping the run
    errorStrategy 'ignore'
    publishDir { "${params.output_dir}/${params.variant_benchmark_subdir}" }, mode: 'copy'

    input:
    path extended_csvs
    val label

    output:
    path ("strata_summary_${label}.xlsx"), emit: report

    script:
    """
    summarise-strata ${extended_csvs} --label ${label} --output "strata_summary_${label}.xlsx"
    """
}

def shell_quote(value) {
    return "'" + value.toString().replace("'", "'\\''") + "'"
}

def named_beds(param, table, unit, rows) {
    def beds = [:]
    rows.each { number, columns ->
        def where = "Invalid '${param}' ${table} ${unit} ${number}"
        if (columns.size() != 2 || !columns.every()) {
            throw new IllegalArgumentException("${where}: expected a name and a BED path.")
        }
        def bed = file(table).parent.resolve(columns[1])
        if (beds.containsKey(columns[0])) {
            throw new IllegalArgumentException("${where}: duplicate name '${columns[0]}'.")
        }
        if (!bed.isFile()) {
            throw new IllegalArgumentException("${where}: BED file not found: ${bed}.")
        }
        beds[columns[0]] = bed
    }
    if (!beds) {
        throw new IllegalArgumentException("Invalid '${param}': ${table} lists no BED files.")
    }
    return beds
}

def stratification_inputs(stratification_tsv) {
    if (!stratification_tsv) {
        return [beds: [], index: '']
    }
    def text
    try {
        text = file(stratification_tsv).readLines()
    }
    catch (error: Exception) {
        throw new IllegalArgumentException("Invalid 'stratification_tsv': cannot read ${stratification_tsv} as text: ${error}")
    }
    def lines = text.indexed(1).findAll { _number, line -> line.trim() && !line.trim().startsWith('#') }
    def beds = named_beds('stratification_tsv', stratification_tsv, 'line', lines.collectEntries { number, line -> [number, line.split('\t', -1)*.trim()] })
    def index = beds.keySet().toList().indexed(1).collect { number, name -> "${name}\tstratification_beds/${number}/${beds[name].name}\n" }
    return [beds: beds.values().toList(), index: index.join('')]
}

def confident_regions_by_sample(confident_regions_csv) {
    if (!confident_regions_csv) {
        return null
    }
    def rows = file(confident_regions_csv).splitCsv(quote: '"').collect { row -> row*.trim() }
    if (!rows || rows[0] != ['sample', 'bed']) {
        throw new IllegalArgumentException("Invalid 'confident_regions_csv': ${confident_regions_csv}. The header must be 'sample,bed'.")
    }
    return named_beds('confident_regions_csv', confident_regions_csv, 'row', rows.drop(1).indexed(1))
}

def sample_sex_by_sample(sample_sex_csv) {
    if (!sample_sex_csv) {
        return null
    }
    def rows = file(sample_sex_csv).splitCsv(quote: '"').collect { row -> row*.trim() }
    if (!rows || rows[0] != ['sample', 'sex']) {
        throw new IllegalArgumentException("Invalid 'sample_sex_csv': ${sample_sex_csv}. The header must be 'sample,sex'.")
    }
    def sexes = [:]
    rows
        .drop(1)
        .indexed(1)
        .each { number, columns ->
            def where = "Invalid 'sample_sex_csv' ${sample_sex_csv} row ${number}"
            if (columns.size() != 2 || !columns[0] || !(columns[1] in ['male', 'female', 'auto', 'none'])) {
                throw new IllegalArgumentException("${where}: expected a sample and male, female, auto or none.")
            }
            if (sexes.containsKey(columns[0])) {
                throw new IllegalArgumentException("${where}: duplicate name '${columns[0]}'.")
            }
            sexes[columns[0]] = columns[1]
        }
    if (!sexes) {
        throw new IllegalArgumentException("Invalid 'sample_sex_csv': ${sample_sex_csv} lists no samples.")
    }
    return sexes
}

def with_sample_inputs(vcf_pairs, regions, sexes) {
    return vcf_pairs.map { sample_name, truth_vcf, query_vcf ->
        [confident_regions_csv: regions, sample_sex_csv: sexes].each { param, values ->
            if (values != null && !values.containsKey(sample_name)) {
                throw new IllegalArgumentException("'${param}' has no row for sample '${sample_name}'.")
            }
        }
        tuple(sample_name, truth_vcf, query_vcf, regions?.get(sample_name) ?: [], sexes?.get(sample_name) ?: '')
    }
}

process run_sompy {
    label "dynamic_resource"
    tag "${sample_name}"
    publishDir { "${params.output_dir}${output_dir ? '/' + output_dir : ''}/sompy" }, mode: 'copy'

    input:
    tuple val(sample_name), path(truth_vcf), path(query_vcf)
    path genome_ref
    path genome_fai
    val sompy_options
    val output_dir
    val label

    output:
    path ("*.stats.csv"), emit: sompy_summary
    path ("${sample_name}*"), emit: sompy_outputs

    script:
    PREFIX = "${sample_name}.${label}"
    SCRATCH_DIR = "${PREFIX}.scratch_sompy"
    """
    export HGREF="${genome_ref}"

    /opt/hap.py/bin/som.py \
    ${truth_vcf} \
    ${query_vcf} \
    -r "${genome_ref}" \
    -o "${PREFIX}" \
    --scratch-prefix ${SCRATCH_DIR} \
    --keep-scratch \
    ${sompy_options}
    """
}

process run_truvari_bench {
    label "dynamic_resource"
    tag "${sample_name}"
    publishDir path: { "${params.output_dir}${output_dir ? '/' + output_dir : ''}/truvari" }, mode: 'copy', saveAs: { filename -> filename == "${sample_name}.${label}" ? filename : null }

    input:
    tuple val(sample_name), path(truth_vcf), path(truth_tbi), path(query_vcf), path(query_tbi)
    path genome_ref
    path genome_fai
    val truvari_options
    val output_dir
    val label

    output:
    path ("*summary.json"), emit: truvari_bench_summary
    path ("*params.json"), emit: truvari_parameters
    tuple val(sample_name), path("${sample_name}.${label}"), emit: truvari_output_dir

    script:
    PREFIX = "${sample_name}.${label}"
    """
    truvari bench \
        --base "${truth_vcf}" \
        --comp "${query_vcf}" \
        --reference "${genome_ref}" \
        --output "${PREFIX}" \
        ${truvari_options}

    # Create temporary copies of summary.json and params.json which can be uniquely identified when passed to summarise_diagnostic_metrics
    cp "${PREFIX}/summary.json" "${PREFIX}.summary.json"
    cp "${PREFIX}/params.json" "${PREFIX}.params.json"
    """
}

process run_truvari_refine {
    label "dynamic_resource"
    tag "${sample_name}"
    publishDir path: { "${params.output_dir}${output_dir ? '/' + output_dir : ''}/truvari" }, mode: 'copy', saveAs: { filename -> filename == "${sample_name}.${label}" ? filename : null }

    input:
    tuple val(sample_name), path(truvari_bench_results)
    path genome_ref
    path genome_fai
    val truvari_options
    val output_dir
    val label

    output:
    path ("*refine.variant_summary.json"), emit: truvari_refine_summary
    tuple val(sample_name), path("${sample_name}.${label}"), emit: truvari_output_dir

    script:
    PREFIX = "${sample_name}.${label}"
    """
    truvari refine \
        --reference "${genome_ref}" \
        ${truvari_options} \
        "${truvari_bench_results}"

    # Create temporary copy if regions were refined, otherwise copy original truvari bench summmary as refine outputs are not generated when unsuccessful
    if [[ -f "${PREFIX}/refine.variant_summary.json" ]]; then
        cp "${PREFIX}/refine.variant_summary.json" "${PREFIX}.refine.variant_summary.json"
    else
        cp "${PREFIX}/summary.json" "${PREFIX}.refine.variant_summary.json"
    fi
    """
}

process run_wittyer {
    label "dynamic_resource"
    tag "${sample_name}"
    containerOptions "-B /home"
    publishDir { "${params.output_dir}${output_dir ? '/' + output_dir : ''}/wittyer" }, mode: 'copy'

    input:
    tuple val(sample_name), path(truth_vcf), path(query_vcf)
    val wittyer_options
    val output_dir
    val label

    output:
    path ("*/*Wittyer.Stats.json"), emit: wittyer_summary
    path ("${sample_name}*"), emit: wittyer_outputs

    script:
    PREFIX = "${sample_name}.${label}"
    // CDI-90 workaround: clean witty.er invalid options
    def clean_options = wittyer_options.replaceAll('--evaluationMode=Default|--evaluationMode=d|--em=Default|--em=d', '')
    """
    witty.er -i "${query_vcf}" -t "${truth_vcf}" -o "${PREFIX}" ${clean_options}
    mv "${PREFIX}/Wittyer.Stats.json" "${PREFIX}/${PREFIX}.Wittyer.Stats.json"
    """
}

process summarise_diagnostic_metrics {
    publishDir { "${params.output_dir}${output_dir ? '/' + output_dir : ''}" }, mode: 'copy'

    input:
    val variant_benchmark_engine
    path raw_variant_benchmark_outputs
    path curated_variant_benchmark_outputs
    val diagnostic_metrics
    val concordance_tp
    val ci_method
    val ci_level
    val output_dir
    val decimals
    val include_all_data_csv

    output:
    path ("${PREFIX}*"), emit: variant_benchmark_summary

    script:
    PREFIX = "diagnostic_metrics"
    """
    summarise-diagnostic-metrics --metrics ${diagnostic_metrics} \
        --engine "${variant_benchmark_engine}" \
        ${raw_variant_benchmark_outputs != [] ? "--raw-files " + raw_variant_benchmark_outputs.findAll { file -> !file.name.endsWith('.params.json') }.join(' ') : ""} \
        ${curated_variant_benchmark_outputs != [] ? "--curated-files " + curated_variant_benchmark_outputs.findAll { file -> !file.name.endsWith('.params.json') }.join(' ') : ""} \
        --tp-method "${concordance_tp}" \
        --ci-method "${ci_method}" \
        --ci-level ${ci_level} \
        --prefix "${PREFIX}" \
        --decimals ${decimals} \
        --include-all-data-csv "${include_all_data_csv}"
    """
}
