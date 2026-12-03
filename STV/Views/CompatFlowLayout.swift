import SwiftUI

/// iOS 15 flow metadata. Native Layout containers keep their own layout values on iOS 16+.
struct CompatFlowItem: Hashable {
    var basis: Double = -1
    var grow: Double = 0
    var wrapBefore = false
}

/// A bounded, preference-measured flow for iOS 15. Each child is rendered once; changing
/// the width only remeasures its height, rather than feeding the measured height into its proposal.
struct CompatFlowLayout<Content: View>: View {
    var spacing: CGFloat = 8
    var items: [CompatFlowItem] = []
    var measurementID: AnyHashable = 0
    @ViewBuilder var content: Content

    var body: some View {
        _VariadicView.Tree(CompatFlowRoot(spacing: spacing, items: items, measurementID: measurementID)) { content }
    }
}

private struct CompatFlowRoot: _VariadicView_UnaryViewRoot {
    let spacing: CGFloat
    let items: [CompatFlowItem]
    let measurementID: AnyHashable

    func body(children: _VariadicView.Children) -> some View {
        CompatMeasuredFlow(children: children, spacing: spacing, items: items, measurementID: measurementID)
    }
}

private struct CompatFlowMeasurement: Equatable {
    var size: CGSize
    var natural: Bool
}

private struct CompatFlowMeasurements: PreferenceKey {
    static var defaultValue: [AnyHashable: CompatFlowMeasurement] = [:]
    static func reduce(value: inout [AnyHashable: CompatFlowMeasurement], nextValue: () -> [AnyHashable: CompatFlowMeasurement]) {
        value.merge(nextValue(), uniquingKeysWith: { _, new in new })
    }
}

private struct CompatMeasuredFlow: View {
    let children: _VariadicView.Children
    let spacing: CGFloat
    let items: [CompatFlowItem]
    let measurementID: AnyHashable
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @State private var naturalSizes: [AnyHashable: CGSize] = [:]
    @State private var fittedSizes: [AnyHashable: CGSize] = [:]
    @State private var height: CGFloat = 1

    private struct Placement {
        var origin: CGPoint
        var width: CGFloat
    }

    var body: some View {
        GeometryReader { geometry in
            let width = geometry.size.width.isFinite ? max(1, geometry.size.width) : 320
            let placements = arrange(width: width)
            ZStack(alignment: .topLeading) {
                ForEach(Array(children.enumerated()), id: \.element.id) { index, child in
                    let flex = !items.isEmpty
                    let natural = flex && naturalSizes[child.id] == nil
                    let placement = placements[index]
                    child
                        .fixedSize(horizontal: natural, vertical: true)
                        .frame(width: flex && !natural ? placement.width : nil, alignment: .leading)
                        .background(GeometryReader { proxy in
                            Color.clear.preference(key: CompatFlowMeasurements.self, value: [child.id: .init(size: proxy.size, natural: natural)])
                        })
                        .frame(maxWidth: flex ? nil : width, alignment: .leading)
                        .offset(x: placement.origin.x, y: placement.origin.y)
                }
            }
            .frame(width: width, alignment: .topLeading)
            .onPreferenceChange(CompatFlowMeasurements.self) { measurements in
                var natural = naturalSizes
                var fitted = fittedSizes
                let ids = Set(children.map(\.id))
                natural = natural.filter { ids.contains($0.key) }
                fitted = fitted.filter { ids.contains($0.key) }
                for (id, measurement) in measurements {
                    let size = measurement.size
                    guard size.width.isFinite, size.height.isFinite else { continue }
                    if items.isEmpty || measurement.natural { natural[id] = size }
                    fitted[id] = size
                }
                if natural != naturalSizes { naturalSizes = natural }
                if fitted != fittedSizes { fittedSizes = fitted }
                let next = totalHeight(width: width, natural: natural, fitted: fitted)
                if abs(height - next) > 0.5 { height = next }
            }
            .onChange(of: width) { newWidth in
                // Reflow can change row count even when every child's size stays identical.
                let next = totalHeight(width: newWidth, natural: naturalSizes, fitted: fittedSizes)
                if abs(height - next) > 0.5 { height = next }
            }
        }
        .frame(height: children.isEmpty ? 0 : height)
        .onChange(of: measurementID) { _ in resetMeasurements() }
        .onChange(of: dynamicTypeSize) { _ in resetMeasurements() }
    }

    private func resetMeasurements() {
        naturalSizes = [:]
        fittedSizes = [:]
    }

    private func rows(width: CGFloat, natural: [AnyHashable: CGSize]) -> [[(Int, CGFloat)]] {
        var result: [[(Int, CGFloat)]] = []
        var row: [(Int, CGFloat)] = []
        var used: CGFloat = 0
        for (index, child) in children.enumerated() {
            let item = items.indices.contains(index) ? items[index] : CompatFlowItem()
            let ideal = natural[child.id]?.width ?? 0
            let basis = item.basis.isFinite && item.basis > 0 ? width * CGFloat(min(1, item.basis)) : ideal
            let w = min(width, max(0, basis))
            if !row.isEmpty && (item.wrapBefore || used + spacing + w > width) {
                result.append(row); row = []; used = 0
            }
            row.append((index, w))
            used += w + (row.count > 1 ? spacing : 0)
        }
        if !row.isEmpty { result.append(row) }
        return result.map { row in
            let extra = max(0, width - row.reduce(0) { $0 + $1.1 } - CGFloat(max(0, row.count - 1)) * spacing)
            func grow(_ index: Int) -> CGFloat {
                guard items.indices.contains(index), items[index].grow.isFinite else { return 0 }
                return CGFloat(max(0, items[index].grow))
            }
            let total = row.reduce(CGFloat.zero) { $0 + grow($1.0) }
            return row.map { index, w in (index, w + (total > 0 ? extra * grow(index) / total : 0)) }
        }
    }

    private func arrange(width: CGFloat) -> [Placement] {
        var result = Array(repeating: Placement(origin: .zero, width: 0), count: children.count)
        var y: CGFloat = 0
        for row in rows(width: width, natural: naturalSizes) {
            var x: CGFloat = 0
            var rowHeight: CGFloat = 0
            for (index, w) in row {
                result[index] = Placement(origin: CGPoint(x: x, y: y), width: w)
                rowHeight = max(rowHeight, fittedSizes[children[index].id]?.height ?? 0)
                x += w + spacing
            }
            y += rowHeight + spacing
        }
        return result
    }

    private func totalHeight(width: CGFloat, natural: [AnyHashable: CGSize], fitted: [AnyHashable: CGSize]) -> CGFloat {
        let rows = rows(width: width, natural: natural)
        return rows.reduce(CGFloat.zero) { height, row in
            height + (row.map { fitted[children[$0.0].id]?.height ?? 0 }.max() ?? 0)
        } + CGFloat(max(0, rows.count - 1)) * spacing
    }
}
