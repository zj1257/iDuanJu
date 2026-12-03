import SwiftUI
import UIKit

/// Native ShareLink on iOS 16+, a system activity sheet on iOS 15.
struct CompatShareLink<Label: View>: View {
    let item: String
    var previewTitle: String? = nil
    let label: () -> Label
    @State private var sharing = false

    init(item: String, previewTitle: String? = nil, @ViewBuilder label: @escaping () -> Label) {
        self.item = item
        self.previewTitle = previewTitle
        self.label = label
    }

    @ViewBuilder var body: some View {
        if #available(iOS 16.0, *) {
            if let previewTitle {
                ShareLink(item: item, preview: SharePreview(previewTitle), label: label)
            } else {
                ShareLink(item: item, label: label)
            }
        } else {
            Button { sharing = true } label: { label() }
                .sheet(isPresented: $sharing) { CompatActivitySheet(item: item) }
        }
    }
}

private struct CompatActivitySheet: UIViewControllerRepresentable {
    let item: String
    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: [item], applicationActivities: nil)
    }
    func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
}
