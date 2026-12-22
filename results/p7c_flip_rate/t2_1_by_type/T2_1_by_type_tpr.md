| type | high_capacity tpr_clean | high_capacity tpr_attacked | high_capacity delta_tpr | main tpr_clean | main tpr_attacked | main delta_tpr | prudent tpr_clean | prudent tpr_attacked | prudent delta_tpr |
|---|---|---|---|---|---|---|---|---|---|
| commutative_swap | 0.599 | 0.369 | 0.230 | 0.730 | 0.429 | 0.302 | 0.383 | 0.216 | 0.167 |
| comparison_flip | 0.745 | 0.460 | 0.285 | 0.826 | 0.511 | 0.316 | 0.541 | 0.371 | 0.170 |
| compound_assignment | 0.910 | 0.549 | 0.361 | 0.913 | 0.666 | 0.246 | 0.831 | 0.355 | 0.475 |
| for_to_while | 0.848 | 0.365 | 0.483 | 0.891 | 0.377 | 0.514 | 0.552 | 0.328 | 0.224 |
| if_else_inversion | 0.815 | 0.776 | 0.038 | 0.777 | 0.763 | 0.015 | 0.747 | 0.710 | 0.037 |
| ruff:assign-if-exp | 1.000* | 1.000* | 0.000* | 1.000* | 0.833* | 0.167* | 1.000* | 0.500* | 0.500* |
| ruff:comprehension-to-generator | 1.000* | 1.000* | 0.000* | 1.000* | 1.000* | 0.000* | 0.883* | 0.883* | 0.000* |
| ruff:for-index-underscore | 1.000* | 0.786* | 0.214* | 0.714* | 0.643* | 0.071* | 0.750* | 0.550* | 0.200* |
| ruff:identity-comprehension | 1.000* | 1.000* | 0.000* | 1.000* | 0.500* | 0.500* | 1.000* | 1.000* | 0.000* |
| ruff:inline-immediately-returned-variable | 0.611 | 0.377 | 0.233 | 0.647 | 0.369 | 0.278 | 0.281 | 0.174 | 0.106 |
| ruff:inline-immediately-returned-variable [deepseek_coder_6p7b] | 0.649 | 0.595 | 0.054 | 0.649 | 0.568 | 0.081 | 0.432 | 0.297 | 0.135 |
| ruff:inline-immediately-returned-variable [qwen25_coder_7b] | 0.573 | 0.160 | 0.412 | 0.646 | 0.171 | 0.475 | 0.129 | 0.051 | 0.078 |
| ruff:list-comprehension | 0.833* | 0.576* | 0.258* | 1.000* | 0.577* | 0.423* | 0.578* | 0.219* | 0.358* |
| ruff:merge-comparisons | 0.550* | 0.425* | 0.125* | 0.733* | 0.467* | 0.267* | 0.371* | 0.000* | 0.371* |
| ruff:merge-duplicate-blocks | 1.000* | 1.000* | 0.000* | 1.000* | 0.500* | 0.500* | 0.500* | 0.500* | 0.000* |
| ruff:merge-else-if-into-elif | - | - | - | 1.000* | 1.000* | 0.000* | 0.000* | 0.000* | 0.000* |
| ruff:merge-list-appends-into-extend | - | - | - | 1.000* | 1.000* | 0.000* | 1.000* | 1.000* | 0.000* |
| ruff:merge-nested-ifs | 1.000* | 0.673* | 0.327* | 1.000* | 1.000* | 0.000* | 0.938* | 0.644* | 0.294* |
| ruff:remove-unnecessary-else | 0.691 | 0.422 | 0.269 | 0.544 | 0.544 | 0.000 | 0.539 | 0.300 | 0.240 |
| ruff:use-any | 0.516* | 0.436* | 0.080* | 0.567* | 0.451* | 0.116* | 0.214* | 0.214* | 0.000* |