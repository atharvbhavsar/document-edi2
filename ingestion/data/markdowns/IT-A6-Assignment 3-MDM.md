# Group No: 6               Assignment-3

## Submitted By:
- Neel Ballare (33)
- Samruddha Barhanpurkar (35)
- Kriśka Bharāya (43)
- Atharv Bhavsar (44)
- Jyośraditya Bhosale (45)

## Class Division: IT-A

## Case Study: Johnson &#x26; Johnson (Sterile Surgical Instrument Manufacturing)

### Introduction
In the healthcare industry, sterility and product quality are extremely important because medical devices directly impact patient safety. Johnson &#x26; Johnson is one of the world’s leading healthcare companies known for producing pharmaceuticals, medical devices, and surgical equipment used in hospitals globally. In the manufacturing of sterile surgical instruments and medical devices, strict quality standards must be followed to prevent infections and complications during surgery. To improve manufacturing efficiency and ensure consistent product quality, Johnson &#x26; Johnson implemented Six Sigma in its production process. The focus was on reducing defects in surgical instrument sterilization and packaging processes.
# Problem Statement
Hospitals reported issues related to surgical instrument packaging and sterilization. Key challenges included:
- Variability in sterilization cycle time
- Occasional packaging defects leading to contamination risk
- Inconsistent sealing of sterile packs
- Production delays due to rework and inspection failures

These issues increased quality control costs and risk to patient safety.

# Six Sigma Methodology Used (DMAIC)

## Define
The main goal was to improve the reliability of the sterile packaging process for surgical instruments.

### Objective
Reduce defects in sterilized surgical instrument packaging and ensure consistent sterilization cycle performance.

### Customers
- Hospitals
- Surgeons
- Healthcare providers

### Critical To Quality (CTQs)
- Sterility assurance level
- Packaging seal strength
- Sterilization cycle time
- Defect rate in packaging

## Measure
Data was collected from the sterilization process of surgical instrument packaging lines. The key parameter analyzed was sterilization cycle time, which must remain within a specific range to ensure complete sterilization.

### Sample Sterilization Time Data (minutes)
46, 48, 47, 49, 50, 45, 47, 48, 46, 49

### Specification limits defined by quality standards:
- USL (Upper Specification Limit) = 52 minutes
- LSL (Lower Specification Limit) = 44 minutes
- Target sterilization time = 48 minutes

From collected data:
- Mean (μ) = 47.5 minutes
- Standard deviation (σ) ≈ 1.6 minutes

## Analyze
Using Six Sigma analysis, Johnson &#x26; Johnson identified several root causes affecting the sterilization process.
1. Equipment variability: Sterilization machines sometimes operated at slightly different temperatures.
2. Packaging material inconsistencies: Variation in packaging material thickness affected sealing quality.
3. Operator variability: Different technicians followed slightly different sterilization procedures.
4. Preventive maintenance gaps: Infrequent maintenance increased machine performance variation.

### Process Capability Analysis
Process capability indices were calculated to evaluate the sterilization process performance.

1. Cp (Process Capability) = \(\frac{USL - LSL}{6 \sigma}\) = \(\frac{52 - 44}{6 \times 1.6}\) = \(\frac{8}{9.6}\)

Cp ≈ 0.83

### Interpretation
- Cp &#x3C; 1 indicates the process variation is too large.
- The sterilization process was not consistently meeting specification limits.
### Process Capability Index (Cpk)

Cpk (Process Capability Index) =
\[
Cpk = \frac{(USL - \mu)}{3\sigma} \quad \text{and} \quad Cpk = \frac{(\mu - LSL)}{3\sigma}
\]

Where:
- USL = Upper Specification Limit
- LSL = Lower Specification Limit
- μ = Process Mean
- σ = Process Standard Deviation

Cpk ≈ 0.73

### Interpretation
- Cpk &#x3C; 1 indicates the process is not well centered.
- Some sterilization cycles were too short, risking improper sterilization.

### Improve
Johnson &#x26; Johnson implemented several improvements:
- **Standardized Sterilization Protocols**
All operators followed identical sterilization procedures.

- **Equipment Calibration**
Regular calibration ensured consistent temperature and pressure levels.

- **Improved Packaging Materials**
Uniform packaging materials improved sealing consistency.

- **Preventive Maintenance Schedule**
Scheduled maintenance reduced machine variability.

### Control
To sustain improvements, the company introduced:
- Continuous process monitoring systems
- Quality control charts for sterilization time
- Routine equipment inspection schedules
- Operator certification programs
# Results (After Improvements)

After process improvements:
- New mean sterilization time = 48 minutes
- New standard deviation = 1.0 minute

## New Capability Calculations

Cp = \( \frac{52 - 44}{6 \times 1} \)

Cp ≈ 1.33

### Interpretation
The sterilization process is now capable of meeting quality specifications consistently.

Cpk = \( \min \left( \frac{52 - 48}{3}, \frac{48 - 44}{3} \right) \)

Cpk ≈ 1.33

### Interpretation
The process is well centered and stable.

## Long-Term Performance Analysis
- Long-term standard deviation (s) ≈ 1.2 minutes

Pp (Process Performance) = \( \frac{8}{6} \)

Pp ≈ 1.11
Ppk (Process Performance Index) =       52 − 48, 48 − 44

Ppk ≈ 1.11                                           3.6                   3.6

Final Results
| Index | Before Improvement | After Improvement |
|-------|--------------------|-------------------|
| Cp    | 0.83               | 1.33              |
| Cpk   | 0.73               | 1.33              |
| Pp    | 0.90               | 1.11              |
| Ppk   | 0.78               | 1.11              |

Observed Improvements
- Reduced sterilization process variation
- Improved packaging quality
- Reduced product defects
- Higher patient safety standards
# Conclusion

By implementing Six Sigma DMAIC methodology, Johnson &#x26; Johnson significantly improved the reliability of its surgical instrument sterilization process. The improved values of Cp, Cpk, Pp, and Ppk indicate that the process became stable, centered, and capable of meeting strict healthcare quality standards. This improvement enhanced patient safety, reduced manufacturing defects, and increased production efficiency, reinforcing Johnson &#x26; Johnson’s commitment to high-quality healthcare products.